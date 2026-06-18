#!/usr/bin/env python3
"""Regenerate tests/fixtures/images/minimal.jpg and verify_face.jpg."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np

from app.core.config import get_settings
from app.core.insightface_loader import load_insightface_detect, shutdown_insightface, warmup_insightface_detect
from app.services.face_detector import FaceDetector, NoFaceDetectedError

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "images"


def blank_jpeg_bytes(*, width: int = 640, height: int = 480) -> bytes:
    """Valid decodable JPEG with no face (same logic as tests/conftest.py)."""
    image = np.full((height, width, 3), 128, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    if not ok:
        raise RuntimeError("Failed to encode blank JPEG")
    return encoded.tobytes()


def write_minimal_jpeg() -> Path:
    path = FIXTURES_DIR / "minimal.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blank_jpeg_bytes(width=640, height=480))
    return path


def write_verify_face_jpeg() -> Path:
    from tests.datasets.cfbd import image_paths_for_identity, iter_identity_keys, load_rgb_image

    path = FIXTURES_DIR / "verify_face.jpg"

    candidates: list[Path] = []
    for model_id in iter_identity_keys()[:5]:
        candidates.extend(image_paths_for_identity(model_id))

    if not candidates:
        raise RuntimeError("No CFBD images found for the first 5 models")

    shutdown_insightface()
    app = load_insightface_detect(get_settings())
    if app is None:
        raise RuntimeError(
            "InsightFace not loaded — run: python scripts/fetch_models.py "
            "and ensure data/CFBD exists (https://osf.io/nb963/overview)"
        )
    warmup_insightface_detect(app)
    detector = FaceDetector(insightface_app=app)

    best_path: Path | None = None
    best_confidence = -1.0

    for candidate in candidates:
        try:
            face = detector.detect_largest(load_rgb_image(candidate))
        except NoFaceDetectedError:
            continue
        if face.confidence > best_confidence:
            best_confidence = face.confidence
            best_path = candidate

    shutdown_insightface()

    if best_path is None:
        raise RuntimeError("No detectable face found among the first 5 CFBD models")

    image_bgr = cv2.imread(str(best_path))
    if image_bgr is None:
        raise RuntimeError(f"Failed to read selected image: {best_path}")
    ok, encoded = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not ok:
        raise RuntimeError(f"Failed to encode selected image: {best_path}")

    path.write_bytes(encoded.tobytes())
    print(f"verify_face.jpg <= {best_path.name} (det_confidence={best_confidence:.4f})")
    return path


def main() -> None:
    minimal = write_minimal_jpeg()
    verify = write_verify_face_jpeg()
    print(f"Wrote {minimal} ({minimal.stat().st_size} bytes)")
    print(f"Wrote {verify} ({verify.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
