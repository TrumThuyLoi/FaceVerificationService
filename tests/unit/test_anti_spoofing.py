"""Unit tests for AntiSpoofing service (Phase 4 — 4.2)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import torch

from app.services.anti_spoofing import LIVE_CLASS_INDEX, AntiSpoofing, AntiSpoofingNotLoadedError
from app.services.face_detector import FaceDetection
from app.utils.anti_spoof_crop import (
    crop_face_for_anti_spoof,
    insightface_bbox_to_xywh,
    parse_anti_spoof_model_name,
)

SAMPLE_IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)
SAMPLE_BBOX = (100.0, 80.0, 200.0, 220.0)
DEFAULT_MODEL_PATH = "models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth"


def _mock_model(*, live_logit: float = 3.0, spoof_logits: tuple[float, float] = (-1.0, -1.0)) -> MagicMock:
    logits = torch.tensor([[spoof_logits[0], live_logit, spoof_logits[1]]], dtype=torch.float32)
    model = MagicMock(return_value=logits)
    return model


def test_parse_anti_spoof_model_name_extracts_scale_and_size() -> None:
    height, width, scale = parse_anti_spoof_model_name("2.7_80x80_MiniFASNetV2.pth")

    assert (height, width, scale) == (80, 80, 2.7)


def test_insightface_bbox_to_xywh() -> None:
    assert insightface_bbox_to_xywh((10.4, 20.6, 50.4, 80.6)) == (10, 21, 40, 60)


def test_crop_face_for_anti_spoof_returns_80x80_bgr() -> None:
    image = np.random.randint(0, 255, (120, 160, 3), dtype=np.uint8)

    crop = crop_face_for_anti_spoof(image, (20.0, 20.0, 80.0, 100.0), scale=2.7)

    assert crop.shape == (80, 80, 3)
    assert crop.dtype == np.uint8


def test_anti_spoofing_returns_live_class_probability() -> None:
    service = AntiSpoofing(
        model=_mock_model(live_logit=4.0, spoof_logits=(-2.0, -2.0)),
        model_path=DEFAULT_MODEL_PATH,
    )

    live_score = service.score(SAMPLE_IMAGE, SAMPLE_BBOX)

    assert 0.0 <= live_score <= 1.0
    assert live_score > 0.9


def test_anti_spoofing_score_face_delegates_to_bbox() -> None:
    service = AntiSpoofing(model=_mock_model(live_logit=2.0), model_path=DEFAULT_MODEL_PATH)
    face = FaceDetection(
        bbox=SAMPLE_BBOX,
        confidence=0.99,
        landmarks=np.zeros((5, 2), dtype=np.float32),
    )

    score = service.score_face(SAMPLE_IMAGE, face)

    assert 0.0 <= score <= 1.0


def test_anti_spoofing_low_score_for_spoof_like_logits() -> None:
    service = AntiSpoofing(
        model=_mock_model(live_logit=-2.0, spoof_logits=(4.0, 4.0)),
        model_path=DEFAULT_MODEL_PATH,
    )

    live_score = service.score(SAMPLE_IMAGE, SAMPLE_BBOX)

    assert live_score < 0.1


def test_anti_spoofing_raises_when_model_not_loaded() -> None:
    service = AntiSpoofing(model=None, model_path=DEFAULT_MODEL_PATH)

    with pytest.raises(AntiSpoofingNotLoadedError):
        service.score(SAMPLE_IMAGE, SAMPLE_BBOX)


@pytest.mark.parametrize(
    "bad_image",
    [
        np.zeros((64, 64), dtype=np.uint8),
        np.zeros((64, 64, 3), dtype=np.float32),
        "not-an-array",
    ],
)
def test_anti_spoofing_rejects_invalid_image(bad_image: object) -> None:
    service = AntiSpoofing(model=_mock_model(), model_path=DEFAULT_MODEL_PATH)

    with pytest.raises((TypeError, ValueError)):
        service.score(bad_image, SAMPLE_BBOX)  # type: ignore[arg-type]


def test_live_class_index_is_one() -> None:
    assert LIVE_CLASS_INDEX == 1


def test_anti_spoofing_model_tensor_uses_sfas_value_range() -> None:
    crop = np.full((80, 80, 3), 200, dtype=np.uint8)

    tensor = AntiSpoofing._to_model_tensor(crop)

    assert tensor.shape == (1, 3, 80, 80)
    assert tensor.dtype == torch.float32
    assert float(tensor.max()) == pytest.approx(200.0)
    assert float(tensor.min()) == pytest.approx(200.0)


def test_anti_spoofing_uses_sfas_crop_scale_from_weight_filename() -> None:
    service = AntiSpoofing(model=_mock_model(), model_path=DEFAULT_MODEL_PATH)

    with patch("app.services.anti_spoofing.crop_face_for_anti_spoof") as mock_crop:
        mock_crop.return_value = np.zeros((80, 80, 3), dtype=np.uint8)
        service.score(SAMPLE_IMAGE, SAMPLE_BBOX)

    mock_crop.assert_called_once_with(
        SAMPLE_IMAGE,
        SAMPLE_BBOX,
        scale=2.7,
        output_size=80,
    )
