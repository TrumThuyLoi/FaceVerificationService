"""POST /drivers/register — contract tests (docs/API.md, Phase 6)."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.db.session import get_db
from app.services.driver_registration_service import RegisterOutcome
from tests.conftest import MINIMAL_JPEG
from tests.support.face_api_ids import FACE_API_GENERIC_DRIVER_ID

_REFERENCE_IMAGE_PATH = f"{FACE_API_GENERIC_DRIVER_ID}/reference.jpg"


def _register_request(
    client: TestClient,
    *,
    driver_id: str = FACE_API_GENERIC_DRIVER_ID,
    full_name: str = "Nguyen Van A",
    filename: str = "reference.jpg",
    content: bytes = MINIMAL_JPEG,
    content_type: str = "image/jpeg",
    api_key: str | None = "test-api-key",
) -> httpx.Response:
    headers = {"X-API-Key": api_key} if api_key is not None else {}
    return client.post(
        "/drivers/register",
        data={"driver_id": driver_id, "full_name": full_name},
        files={"image": (filename, content, content_type)},
        headers=headers,
    )


def _mock_driver_repository(*, exists: bool) -> MagicMock:
    repo = MagicMock()
    repo.exists.return_value = exists
    return repo


def _success_outcome() -> RegisterOutcome:
    return RegisterOutcome(
        success=True,
        data={
            "driver_id": FACE_API_GENERIC_DRIVER_ID,
            "full_name": "Nguyen Van A",
            "reference_image_path": _REFERENCE_IMAGE_PATH,
        },
        error=None,
        processing_time_ms=10,
        embedding=[1.0] + [0.0] * (EMBEDDING_DIM - 1),
    )


def _mock_db() -> Iterator[MagicMock]:
    db = MagicMock()
    yield db


@pytest.fixture
def client_register(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock]]:
    """TestClient with repository, DB session, and registration service mocked."""
    mock_repo = _mock_driver_repository(exists=False)
    mock_db = MagicMock()
    mock_service = MagicMock()
    success = _success_outcome()
    mock_service.register.return_value = success
    mock_service.persist_registration.return_value = success

    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    def _override_db() -> Iterator[MagicMock]:
        yield mock_db

    client.app.dependency_overrides[get_db] = _override_db

    with patch("app.api.register._registration_service", return_value=mock_service):
        with patch("app.api.register.process_register_audit_background") as mock_audit:
            yield client, mock_repo, mock_db, mock_service, mock_audit

    client.app.dependency_overrides.pop(get_driver_repository, None)
    client.app.dependency_overrides.pop(get_db, None)
    get_settings.cache_clear()


def test_register_success_persists_before_response(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, mock_repo, mock_db, mock_service, mock_audit = client_register
    response = _register_request(client)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["error"] is None
    assert body["data"] == {
        "driver_id": FACE_API_GENERIC_DRIVER_ID,
        "full_name": "Nguyen Van A",
        "reference_image_path": _REFERENCE_IMAGE_PATH,
    }
    assert body["request_id"]
    mock_repo.exists.assert_called_once_with(FACE_API_GENERIC_DRIVER_ID)
    mock_service.register.assert_called_once()
    mock_service.persist_registration.assert_called_once()
    persist_kwargs = mock_service.persist_registration.call_args.kwargs
    assert persist_kwargs["driver_repository"] is mock_repo
    assert persist_kwargs["image_bytes"] == MINIMAL_JPEG
    assert persist_kwargs["content_type"] == "image/jpeg"
    mock_db.commit.assert_called_once()
    mock_db.rollback.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["final_result"] == "registered"
    assert mock_audit.call_args.kwargs["image_bytes"] == MINIMAL_JPEG


def test_register_persist_failure_rolls_back(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_repo = _mock_driver_repository(exists=False)
    mock_db = MagicMock()
    mock_service = MagicMock()
    pipeline_success = _success_outcome()
    mock_service.register.return_value = pipeline_success
    mock_service.persist_registration.return_value = RegisterOutcome(
        success=False,
        data={
            "driver_id": FACE_API_GENERIC_DRIVER_ID,
            "full_name": "Nguyen Van A",
            "reference_image_path": None,
        },
        error={"code": "DATABASE_ERROR", "message": "Database error"},
        processing_time_ms=10,
        embedding=None,
    )

    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    def _override_db() -> Iterator[MagicMock]:
        yield mock_db

    client.app.dependency_overrides[get_db] = _override_db

    with patch("app.api.register._registration_service", return_value=mock_service):
        with patch("app.api.register.process_register_audit_background") as mock_audit:
            response = _register_request(client)

    client.app.dependency_overrides.pop(get_driver_repository, None)
    client.app.dependency_overrides.pop(get_db, None)
    get_settings.cache_clear()

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "DATABASE_ERROR"
    mock_db.rollback.assert_called_once()
    mock_db.commit.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "DATABASE_ERROR"


def test_register_driver_already_exists(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_repo = _mock_driver_repository(exists=True)
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
    with patch("app.api.register.process_register_audit_background") as mock_audit:
        response = _register_request(client)

    client.app.dependency_overrides.pop(get_driver_repository, None)
    get_settings.cache_clear()

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {
        "code": "DRIVER_ALREADY_EXISTS",
        "message": "Driver already exists",
    }
    assert body["data"] == {
        "driver_id": FACE_API_GENERIC_DRIVER_ID,
        "full_name": "Nguyen Van A",
        "reference_image_path": None,
    }
    mock_repo.exists.assert_called_once_with(FACE_API_GENERIC_DRIVER_ID)
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "DRIVER_ALREADY_EXISTS"
    assert mock_audit.call_args.kwargs["image_bytes"] == MINIMAL_JPEG
    assert mock_audit.call_args.kwargs["processing_time_ms"] == 0


def test_register_unauthorized_without_api_key(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, _mock_repo, _mock_db, _mock_service, mock_audit = client_register
    response = _register_request(client, api_key=None)

    assert response.status_code == 401
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {"code": "UNAUTHORIZED", "message": "Unauthorized"}
    mock_audit.assert_not_called()


def test_register_unauthorized_wrong_api_key(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, _mock_repo, _mock_db, _mock_service, mock_audit = client_register
    response = _register_request(client, api_key="wrong")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    mock_audit.assert_not_called()


def test_register_invalid_image_extension(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, mock_repo, _mock_db, mock_service, mock_audit = client_register
    response = _register_request(
        client,
        filename="reference.txt",
        content=b"not-an-image",
        content_type="text/plain",
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {"code": "INVALID_IMAGE", "message": "Invalid image file"}
    assert body["data"] == {
        "driver_id": FACE_API_GENERIC_DRIVER_ID,
        "full_name": "Nguyen Van A",
        "reference_image_path": None,
    }
    mock_repo.exists.assert_not_called()
    mock_service.register.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "INVALID_IMAGE"
    assert mock_audit.call_args.kwargs.get("image_bytes") is None


def test_register_invalid_image_empty_file(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, mock_repo, _mock_db, mock_service, mock_audit = client_register
    response = _register_request(client, content=b"")

    assert response.status_code == 200
    assert response.json()["error"]["code"] == "INVALID_IMAGE"
    mock_repo.exists.assert_not_called()
    mock_service.register.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "INVALID_IMAGE"


def test_register_invalid_image_empty_driver_id(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, mock_repo, _mock_db, _mock_service, _mock_audit = client_register
    response = _register_request(client, driver_id="   ")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"
    assert body["data"]["driver_id"] is None
    assert body["data"]["full_name"] == "Nguyen Van A"
    mock_repo.exists.assert_not_called()


def test_register_invalid_image_empty_full_name(
    client_register: tuple[TestClient, MagicMock, MagicMock, MagicMock, MagicMock],
) -> None:
    client, mock_repo, _mock_db, _mock_service, _mock_audit = client_register
    response = _register_request(client, full_name="   ")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"
    assert body["data"]["driver_id"] == FACE_API_GENERIC_DRIVER_ID
    assert body["data"]["full_name"] is None
    mock_repo.exists.assert_not_called()
