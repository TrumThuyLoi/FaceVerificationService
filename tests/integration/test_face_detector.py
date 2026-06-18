"""Integration tests for FaceDetector with real InsightFace model."""

from __future__ import annotations

import pytest

cv2 = pytest.importorskip("cv2")

from app.core.config import get_settings
from app.core.insightface_loader import load_insightface_detect, shutdown_insightface, warmup_insightface_detect
from app.services.face_detector import FaceDetector, NoFaceDetectedError
from tests.datasets.cfbd import is_dataset_available, load_rgb_image, sample_probe_images

pytestmark = [pytest.mark.integration, pytest.mark.dataset]

CI_PROBE_LIMIT = 5


@pytest.fixture(scope="module")
def require_cfbd() -> None:
    if not is_dataset_available():
        pytest.skip(
            "CFBD not found — download from https://osf.io/nb963/overview "
            "and extract to data/CFBD/ or set DATASET_CFBD_PATH"
        )


@pytest.fixture(scope="module")
def insightface_app(require_cfbd: None):
    shutdown_insightface()
    app = load_insightface_detect(get_settings())
    if app is None:
        pytest.skip(
            "InsightFace buffalo_l not available — run: python scripts/fetch_models.py "
            "(see models/README.md, INSIGHTFACE_BUFFALO_L_PATH)"
        )
    warmup_insightface_detect(app)
    yield app
    shutdown_insightface()


@pytest.fixture
def detector(insightface_app) -> FaceDetector:
    return FaceDetector(insightface_app=insightface_app)


def test_face_detector_on_cfbd_subset(detector: FaceDetector) -> None:
    probe_paths = sample_probe_images(limit=CI_PROBE_LIMIT)
    assert probe_paths, "Expected at least one probe image in CFBD"

    for path in probe_paths:
        image = load_rgb_image(path)
        face = detector.detect_largest(image)

        assert face.confidence > 0.0
        assert face.landmarks.shape == (5, 2)
        x1, y1, x2, y2 = face.bbox
        assert x2 > x1 and y2 > y1


def test_detect_largest_raises_on_blank_image(detector: FaceDetector) -> None:
    import numpy as np

    blank = np.full((480, 640, 3), 128, dtype=np.uint8)

    with pytest.raises(NoFaceDetectedError):
        detector.detect_largest(blank)
