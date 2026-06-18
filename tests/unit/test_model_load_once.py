"""PLAN Phase 9 — 9.1: models load once at startup, never per HTTP request."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.db.session import get_db
from app.main import create_app
from app.services.driver_registration_service import RegisterOutcome
from app.services.face_detector import FaceDetection
from tests.conftest import MINIMAL_JPEG

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LOAD_FUNCTIONS = (
    "load_insightface_detect",
    "load_insightface_embedder",
    "load_anti_spoof_model",
)
_ALLOWED_LOAD_PATHS = {
    _REPO_ROOT / "app" / "main.py",
    _REPO_ROOT / "app" / "core" / "insightface_loader.py",
    _REPO_ROOT / "app" / "core" / "insightface_embedder_loader.py",
    _REPO_ROOT / "app" / "core" / "anti_spoof_loader.py",
}

_MOCK_FACE = FaceDetection(
    bbox=(10.0, 10.0, 50.0, 50.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_ALIGNED_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
_PROBE_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_PROBE_EMBEDDING[0] = 1.0


def _iter_request_layer_sources() -> list[Path]:
    paths: list[Path] = []
    for directory in (_REPO_ROOT / "app" / "api", _REPO_ROOT / "app" / "services"):
        paths.extend(sorted(directory.rglob("*.py")))
    return paths


def test_request_layers_do_not_import_model_loaders() -> None:
    """AGENT.md DO NOT — load_* must not appear in API/service request path."""
    violations: list[str] = []
    for path in _iter_request_layer_sources():
        source = path.read_text(encoding="utf-8")
        for symbol in _LOAD_FUNCTIONS:
            if symbol in source:
                violations.append(f"{symbol} referenced in {path.relative_to(_REPO_ROOT)}")
    assert violations == []


def test_only_main_and_loaders_define_model_load_entrypoints() -> None:
    """load_* symbols are confined to startup (main) and loader modules."""
    offenders: list[str] = []
    for path in _REPO_ROOT.joinpath("app").rglob("*.py"):
        if path in _ALLOWED_LOAD_PATHS:
            continue
        source = path.read_text(encoding="utf-8")
        for symbol in _LOAD_FUNCTIONS:
            if symbol in source:
                offenders.append(f"{symbol} in {path.relative_to(_REPO_ROOT)}")
    assert offenders == []


@patch("app.main.warmup_insightface_embedder")
@patch("app.main.load_insightface_embedder")
@patch("app.main.warmup_anti_spoof_model")
@patch("app.main.load_anti_spoof_model")
@patch("app.main.warmup_insightface_detect")
@patch("app.main.load_insightface_detect")
def test_http_verify_and_register_do_not_reload_models(
    mock_load_detect: MagicMock,
    mock_warmup_detect: MagicMock,
    mock_load_spoof: MagicMock,
    mock_warmup_spoof: MagicMock,
    mock_load_embedder: MagicMock,
    mock_warmup_embedder: MagicMock,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Multiple verify/register requests reuse models loaded during lifespan."""
    mock_detect = MagicMock(name="insightface_detect")
    mock_spoof = MagicMock(name="anti_spoof")
    mock_embedder = MagicMock(name="insightface_embedder")
    mock_load_detect.return_value = mock_detect
    mock_load_spoof.return_value = mock_spoof
    mock_load_embedder.return_value = mock_embedder

    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()

    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    mock_repo.get_reference_embedding.return_value = _PROBE_EMBEDDING.tolist()

    def _mock_db() -> Iterator[MagicMock]:
        db = MagicMock()
        yield db

    register_outcome = RegisterOutcome(
        success=True,
        data={
            "driver_id": "D001",
            "full_name": "Nguyen Van A",
            "reference_image_path": "D001/reference.jpg",
        },
        error=None,
        processing_time_ms=10,
        embedding=_PROBE_EMBEDDING.tolist(),
    )

    with (
        patch(
            "app.services.face_detector.FaceDetector.detect_largest",
            return_value=_MOCK_FACE,
        ),
        patch(
            "app.services.anti_spoofing.AntiSpoofing.score_face",
            return_value=0.93,
        ),
        patch(
            "app.services.face_alignment.FaceAlignment.align_face",
            return_value=_ALIGNED_FACE,
        ),
        patch(
            "app.services.face_embedding.FaceEmbedding.embed",
            return_value=_PROBE_EMBEDDING,
        ),
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.register",
            return_value=register_outcome,
        ),
        patch("app.api.verify.process_verify_audit_background"),
        patch("app.api.register.process_register_audit_background"),
    ):
        with TestClient(create_app()) as client:
            client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
            client.app.dependency_overrides[get_db] = _mock_db

            headers = {"X-API-Key": api_key}
            for index in range(3):
                response = client.post(
                    "/verify",
                    data={"driver_id": f"D00{index + 1}"},
                    files={"image": ("probe.jpg", MINIMAL_JPEG, "image/jpeg")},
                    headers=headers,
                )
                assert response.status_code == 200

            for index in range(2):
                response = client.post(
                    "/drivers/register",
                    data={
                        "driver_id": f"R00{index + 1}",
                        "full_name": f"Driver {index + 1}",
                    },
                    files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
                    headers=headers,
                )
                assert response.status_code == 200

    mock_load_detect.assert_called_once()
    mock_warmup_detect.assert_called_once_with(mock_detect)
    mock_load_spoof.assert_called_once()
    mock_warmup_spoof.assert_called_once_with(mock_spoof)
    mock_load_embedder.assert_called_once()
    mock_warmup_embedder.assert_called_once_with(mock_embedder)

    get_settings.cache_clear()
