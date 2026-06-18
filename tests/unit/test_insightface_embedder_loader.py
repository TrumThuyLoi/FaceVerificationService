"""Unit tests for InsightFace buffalo_l embedder startup loader (Phase 5 — 5.2)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.core.config import Settings, get_settings
from app.core import insightface_embedder_loader as loader


@pytest.fixture(autouse=True)
def reset_embedder_state() -> None:
    loader.shutdown_insightface_embedder()
    loader._device_label = "cpu"
    yield
    loader.shutdown_insightface_embedder()
    loader._device_label = "cpu"
    get_settings.cache_clear()


def test_onnx_providers_cpu_only() -> None:
    assert loader._onnx_providers() == ["CPUExecutionProvider"]


@patch("app.core.insightface_embedder_loader._build_embedder_model")
def test_load_insightface_embedder_skips_when_weights_missing(
    mock_build: MagicMock,
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,
        **{"INSIGHTFACE_BUFFALO_L_PATH": str(tmp_path / "buffalo_l")},
    )

    result = loader.load_insightface_embedder(settings)

    assert result is None
    mock_build.assert_not_called()


@patch("app.core.insightface_embedder_loader._build_embedder_model")
def test_load_insightface_embedder_loads_and_prepares(
    mock_build: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pack_dir = tmp_path / "buffalo_l"
    pack_dir.mkdir()
    (pack_dir / loader.RECOGNITION_WEIGHT).write_bytes(b"onnx")

    monkeypatch.setenv("INSIGHTFACE_BUFFALO_L_PATH", str(pack_dir))
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    mock_instance = MagicMock()
    mock_build.return_value = mock_instance

    with patch("app.core.insightface_embedder_loader.resolve_device", return_value="cpu"):
        result = loader.load_insightface_embedder(settings)

    assert result is mock_instance
    mock_build.assert_called_once_with(
        model_file=str(pack_dir / loader.RECOGNITION_WEIGHT),
        providers=["CPUExecutionProvider"],
    )
    mock_instance.prepare.assert_called_once_with(ctx_id=-1)
    assert loader.get_insightface_embedder_device() == "cpu"


@patch("app.core.insightface_embedder_loader._build_embedder_model")
def test_load_insightface_embedder_returns_cached_without_rebuild(
    mock_build: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pack_dir = tmp_path / "buffalo_l"
    pack_dir.mkdir()
    (pack_dir / loader.RECOGNITION_WEIGHT).write_bytes(b"onnx")

    monkeypatch.setenv("INSIGHTFACE_BUFFALO_L_PATH", str(pack_dir))
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    mock_instance = MagicMock()
    mock_build.return_value = mock_instance

    with patch("app.core.insightface_embedder_loader.resolve_device", return_value="cpu"):
        first = loader.load_insightface_embedder(settings)
        second = loader.load_insightface_embedder(settings)

    assert first is mock_instance
    assert second is mock_instance
    mock_build.assert_called_once()


def test_warmup_insightface_embedder_runs_dummy_inference() -> None:
    mock_model = MagicMock()
    loader.warmup_insightface_embedder(mock_model)

    mock_model.get_feat.assert_called_once()
    dummy = mock_model.get_feat.call_args.args[0]
    assert dummy.shape == (112, 112, 3)
    assert dummy.dtype == np.uint8


def test_warmup_insightface_embedder_skips_when_model_missing() -> None:
    loader.warmup_insightface_embedder(None)


@patch("app.main.warmup_insightface_embedder")
@patch("app.main.load_insightface_embedder")
@patch("app.main.warmup_anti_spoof_model")
@patch("app.main.load_anti_spoof_model")
@patch("app.main.warmup_insightface_detect")
@patch("app.main.load_insightface_detect")
def test_lifespan_loads_and_warms_embedder(
    mock_load_detect: MagicMock,
    mock_warmup_detect: MagicMock,
    mock_load_anti_spoof: MagicMock,
    mock_warmup_anti_spoof: MagicMock,
    mock_load_embedder: MagicMock,
    mock_warmup_embedder: MagicMock,
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    mock_detect = MagicMock()
    mock_embedder = MagicMock()
    mock_load_detect.return_value = mock_detect
    mock_load_anti_spoof.return_value = None
    mock_load_embedder.return_value = mock_embedder

    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    mock_load_embedder.assert_called_once()
    mock_warmup_embedder.assert_called_once_with(mock_embedder)
