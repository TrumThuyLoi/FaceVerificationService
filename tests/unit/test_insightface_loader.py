"""Unit tests for InsightFace buffalo_l startup loader (Phase 3 — 3.1)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.core.config import Settings, get_settings
from app.core import insightface_loader as loader


@pytest.fixture(autouse=True)
def reset_insightface_state() -> None:
    loader.shutdown_insightface()
    loader._device_label = "cpu"
    yield
    loader.shutdown_insightface()
    loader._device_label = "cpu"
    get_settings.cache_clear()


def test_buffalo_l_locations() -> None:
    root, name = loader._buffalo_l_locations("/app/models/insightface/buffalo_l")
    assert root == "/app/models/insightface"
    assert name == "buffalo_l"


def test_onnx_providers_cpu_only() -> None:
    assert loader._onnx_providers() == ["CPUExecutionProvider"]


@patch("app.core.insightface_loader._build_face_analysis")
def test_load_insightface_detect_skips_when_weights_missing(
    mock_build: MagicMock,
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,
        **{"INSIGHTFACE_BUFFALO_L_PATH": str(tmp_path / "buffalo_l")},
    )

    result = loader.load_insightface_detect(settings)

    assert result is None
    mock_build.assert_not_called()


@patch("app.core.insightface_loader._build_face_analysis")
def test_load_insightface_detect_loads_and_prepares(
    mock_build: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pack_dir = tmp_path / "buffalo_l"
    pack_dir.mkdir()
    (pack_dir / loader.DETECTOR_WEIGHT).write_bytes(b"onnx")

    monkeypatch.setenv("INSIGHTFACE_BUFFALO_L_PATH", str(pack_dir))
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    mock_instance = MagicMock()
    mock_build.return_value = mock_instance

    with patch("app.core.insightface_loader.resolve_device", return_value="cpu"):
        result = loader.load_insightface_detect(settings)

    assert result is mock_instance
    mock_build.assert_called_once_with(
        name="buffalo_l",
        root=str(tmp_path),
        providers=["CPUExecutionProvider"],
    )
    mock_instance.prepare.assert_called_once_with(ctx_id=-1, det_size=(640, 640))
    assert loader.get_insightface_device() == "cpu"


@patch("app.core.insightface_loader._build_face_analysis")
def test_load_insightface_detect_returns_cached_without_rebuild(
    mock_build: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pack_dir = tmp_path / "buffalo_l"
    pack_dir.mkdir()
    (pack_dir / loader.DETECTOR_WEIGHT).write_bytes(b"onnx")

    monkeypatch.setenv("INSIGHTFACE_BUFFALO_L_PATH", str(pack_dir))
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    mock_instance = MagicMock()
    mock_build.return_value = mock_instance

    with patch("app.core.insightface_loader.resolve_device", return_value="cpu"):
        first = loader.load_insightface_detect(settings)
        second = loader.load_insightface_detect(settings)

    assert first is mock_instance
    assert second is mock_instance
    mock_build.assert_called_once()


def test_warmup_insightface_detect_runs_dummy_inference() -> None:
    mock_app = MagicMock()
    loader.warmup_insightface_detect(mock_app)

    mock_app.get.assert_called_once()
    dummy = mock_app.get.call_args.args[0]
    assert dummy.shape == (640, 640, 3)
    assert dummy.dtype == np.uint8


def test_warmup_insightface_detect_skips_when_app_missing() -> None:
    loader.warmup_insightface_detect(None)


@patch("app.main.warmup_insightface_embedder")
@patch("app.main.load_insightface_embedder")
@patch("app.main.warmup_insightface_detect")
@patch("app.main.load_insightface_detect")
@patch("app.main.warmup_anti_spoof_model")
@patch("app.main.load_anti_spoof_model")
def test_lifespan_loads_and_warms_insightface(
    mock_load_anti_spoof: MagicMock,
    mock_warmup_anti_spoof: MagicMock,
    mock_load: MagicMock,
    mock_warmup: MagicMock,
    mock_load_embedder: MagicMock,
    mock_warmup_embedder: MagicMock,
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    mock_model = MagicMock()
    mock_load.return_value = mock_model
    mock_load_anti_spoof.return_value = None
    mock_load_embedder.return_value = None

    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    mock_load.assert_called_once()
    mock_warmup.assert_called_once_with(mock_model)
    mock_load_anti_spoof.assert_called_once()
    mock_warmup_anti_spoof.assert_not_called()
    mock_load_embedder.assert_called_once()
    mock_warmup_embedder.assert_not_called()
