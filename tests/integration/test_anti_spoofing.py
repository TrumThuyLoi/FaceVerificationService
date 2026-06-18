"""Integration tests for AntiSpoofing with real MiniFASNetV2 weights."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from app.core.anti_spoof_loader import load_anti_spoof_model, shutdown_anti_spoof_model, warmup_anti_spoof_model
from app.core.config import get_settings
from app.core.insightface_loader import load_insightface_detect, shutdown_insightface, warmup_insightface_detect
from app.services.anti_spoofing import AntiSpoofing
from app.services.face_detector import FaceDetector
from tests.conftest import VERIFY_FACE_JPEG

pytestmark = [pytest.mark.integration, pytest.mark.dataset]

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "images"
DEFAULT_LIVE_THRESHOLD = 0.3


@pytest.fixture(scope="module")
def require_models() -> None:
    shutdown_insightface()
    shutdown_anti_spoof_model()

    settings = get_settings()
    insightface_app = load_insightface_detect(settings)
    if insightface_app is None:
        pytest.skip(
            "InsightFace buffalo_l not available — run: python scripts/fetch_models.py"
        )
    warmup_insightface_detect(insightface_app)

    anti_spoof_model = load_anti_spoof_model(settings)
    if anti_spoof_model is None:
        shutdown_insightface()
        pytest.skip(
            "MiniFASNetV2 not available — run: python scripts/fetch_models.py"
        )
    warmup_anti_spoof_model(anti_spoof_model)


@pytest.fixture
def detector(require_models: None) -> FaceDetector:
    return FaceDetector()


@pytest.fixture
def anti_spoofing(require_models: None) -> AntiSpoofing:
    return AntiSpoofing()


def _load_verify_face_rgb() -> np.ndarray:
    image_bgr = cv2.imdecode(np.frombuffer(VERIFY_FACE_JPEG, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert image_bgr is not None
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)


def _degrade_as_spoof(image_rgb: np.ndarray) -> np.ndarray:
    """Simulate print/screen replay — strong blur + heavy JPEG recompression."""
    blurred = cv2.GaussianBlur(image_rgb, (21, 21), 0)
    ok, encoded = cv2.imencode(".jpg", cv2.cvtColor(blurred, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 15])
    assert ok
    decoded_bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    assert decoded_bgr is not None
    return cv2.cvtColor(decoded_bgr, cv2.COLOR_BGR2RGB)


def test_anti_spoofing_live_fixture_scores_as_live(
    detector: FaceDetector,
    anti_spoofing: AntiSpoofing,
) -> None:
    image = _load_verify_face_rgb()
    face = detector.detect_largest(image)

    live_score = anti_spoofing.score_face(image, face)

    assert 0.0 <= live_score <= 1.0
    assert live_score >= DEFAULT_LIVE_THRESHOLD


def test_anti_spoofing_live_scores_higher_than_degraded_spoof(
    detector: FaceDetector,
    anti_spoofing: AntiSpoofing,
) -> None:
    live_image = _load_verify_face_rgb()
    face = detector.detect_largest(live_image)
    live_score = anti_spoofing.score_face(live_image, face)

    spoof_image = _degrade_as_spoof(live_image)
    degraded_score = anti_spoofing.score_face(spoof_image, face)

    assert live_score > degraded_score
