"""Unit tests for MiniFASNetV2 anti-spoof startup loader (Phase 4 — 4.1)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import torch

from app.core.config import Settings, get_settings
from app.core import anti_spoof_loader as loader


@pytest.fixture(autouse=True)
def reset_anti_spoof_state() -> None:
    loader.shutdown_anti_spoof_model()
    loader._device_label = "cpu"
    yield
    loader.shutdown_anti_spoof_model()
    loader._device_label = "cpu"
    get_settings.cache_clear()


def test_conv6_kernel_for_80x80() -> None:
    assert loader._conv6_kernel(80, 80) == (5, 5)


def test_parse_model_spec_from_filename() -> None:
    height, width, kernel = loader._parse_model_spec(
        "/app/models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth"
    )

    assert height == 80
    assert width == 80
    assert kernel == (5, 5)


@patch("app.core.anti_spoof_loader._build_model")
def test_load_anti_spoof_model_skips_when_weights_missing(
    mock_build: MagicMock,
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,
        **{"ANTI_SPOOF_MODEL_PATH": str(tmp_path / "missing.pth")},
    )

    result = loader.load_anti_spoof_model(settings)

    assert result is None
    mock_build.assert_not_called()


@patch("app.core.anti_spoof_loader._build_model")
def test_load_anti_spoof_model_loads_and_evals(
    mock_build: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    weights = tmp_path / loader.DEFAULT_MODEL_FILENAME
    weights.write_bytes(b"pth")

    monkeypatch.setenv("ANTI_SPOOF_MODEL_PATH", str(weights))
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()

    mock_model = MagicMock()
    mock_build.return_value = mock_model

    with (
        patch("app.core.anti_spoof_loader.resolve_device", return_value="cpu"),
        patch("app.core.anti_spoof_loader._load_state_dict") as mock_load_state,
    ):
        result = loader.load_anti_spoof_model(settings)

    assert result is mock_model
    mock_build.assert_called_once_with(conv6_kernel=(5, 5))
    mock_load_state.assert_called_once()
    mock_model.to.assert_called_once()
    mock_model.eval.assert_called_once()
    assert loader.get_anti_spoof_device() == "cpu"


@patch("app.core.anti_spoof_loader._build_model")
def test_load_anti_spoof_model_returns_cached_without_rebuild(
    mock_build: MagicMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    weights = tmp_path / loader.DEFAULT_MODEL_FILENAME
    weights.write_bytes(b"pth")

    monkeypatch.setenv("ANTI_SPOOF_MODEL_PATH", str(weights))
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    mock_model = MagicMock()
    mock_build.return_value = mock_model

    with (
        patch("app.core.anti_spoof_loader.resolve_device", return_value="cpu"),
        patch("app.core.anti_spoof_loader._load_state_dict"),
    ):
        first = loader.load_anti_spoof_model(settings)
        second = loader.load_anti_spoof_model(settings)

    assert first is mock_model
    assert second is mock_model
    mock_build.assert_called_once()


def test_warmup_anti_spoof_model_runs_dummy_forward() -> None:
    mock_model = MagicMock()
    loader._device_label = "cpu"

    loader.warmup_anti_spoof_model(mock_model)

    mock_model.assert_called_once()
    dummy = mock_model.call_args.args[0]
    assert dummy.shape == (1, 3, 80, 80)
    assert dummy.dtype == torch.float32


def test_warmup_anti_spoof_model_skips_when_model_missing() -> None:
    loader.warmup_anti_spoof_model(None)


@patch("app.main.warmup_insightface_embedder")
@patch("app.main.load_insightface_embedder")
@patch("app.main.warmup_anti_spoof_model")
@patch("app.main.load_anti_spoof_model")
@patch("app.main.warmup_insightface_detect")
@patch("app.main.load_insightface_detect")
def test_lifespan_loads_and_warms_both_models(
    mock_load_insightface: MagicMock,
    mock_warmup_insightface: MagicMock,
    mock_load_anti_spoof: MagicMock,
    mock_warmup_anti_spoof: MagicMock,
    mock_load_embedder: MagicMock,
    mock_warmup_embedder: MagicMock,
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    mock_face = MagicMock()
    mock_spoof = MagicMock()
    mock_embedder = MagicMock()
    mock_load_insightface.return_value = mock_face
    mock_load_anti_spoof.return_value = mock_spoof
    mock_load_embedder.return_value = mock_embedder

    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    mock_load_insightface.assert_called_once()
    mock_warmup_insightface.assert_called_once_with(mock_face)
    mock_load_anti_spoof.assert_called_once()
    mock_warmup_anti_spoof.assert_called_once_with(mock_spoof)
    mock_load_embedder.assert_called_once()
    mock_warmup_embedder.assert_called_once_with(mock_embedder)
