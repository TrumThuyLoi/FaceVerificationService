"""InsightFace buffalo_l load and warmup at startup (PLAN Phase 3 — 3.1)."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from app.core.config import Settings, get_settings
from app.core.device import resolve_device
from app.core.paths import ensure_insightface_sdk_symlink

if TYPE_CHECKING:
    from insightface.app import FaceAnalysis

logger = logging.getLogger(__name__)

DETECTOR_WEIGHT = "det_10g.onnx"
WARMUP_IMAGE_SIZE = (640, 640)
ONNX_PROVIDERS_CPU = ["CPUExecutionProvider"]

_insightface_app: FaceAnalysis | None = None
_device_label: str = "cpu"


def _buffalo_l_locations(model_path: str) -> tuple[str, str]:
    """Map INSIGHTFACE_BUFFALO_L_PATH to InsightFace (root, pack_name)."""
    normalized = model_path.rstrip("/")
    return os.path.dirname(normalized), os.path.basename(normalized)


def _onnx_providers() -> list[str]:
    """ONNX Runtime providers — CPU-only (ADR-1)."""
    return list(ONNX_PROVIDERS_CPU)


def _detector_weights_path(settings: Settings) -> str:
    return os.path.join(settings.insightface_buffalo_l_path, DETECTOR_WEIGHT)


def _build_face_analysis(*, name: str, root: str, providers: list[str]) -> Any:
    """Construct FaceAnalysis (separate helper for unit-test patching)."""
    from insightface.app import FaceAnalysis

    return FaceAnalysis(name=name, root=root, providers=providers)


def load_insightface_detect(settings: Settings | None = None) -> Any | None:
    """Load buffalo_l FaceAnalysis for detection on CPU."""
    global _insightface_app, _device_label

    s = settings or get_settings()
    _device_label = resolve_device()
    weights_path = _detector_weights_path(s)

    if not os.path.isfile(weights_path):
        logger.warning(
            "InsightFace buffalo_l detect weights not found at %s — skipping model load",
            weights_path,
        )
        _insightface_app = None
        return None

    if _insightface_app is not None:
        return _insightface_app

    root, pack_name = _buffalo_l_locations(s.insightface_buffalo_l_path)
    ensure_insightface_sdk_symlink(Path(s.insightface_buffalo_l_path))
    providers = _onnx_providers()

    logger.info(
        "Loading InsightFace %s from %s (device=%s, providers=%s)",
        pack_name,
        root,
        _device_label,
        providers,
    )

    try:
        app = _build_face_analysis(name=pack_name, root=root, providers=providers)
        app.prepare(ctx_id=-1, det_size=WARMUP_IMAGE_SIZE)
    except Exception:
        logger.exception("Failed to load InsightFace buffalo_l detect model")
        raise

    _insightface_app = app
    logger.info("InsightFace buffalo_l detect ready on %s", _device_label)
    return app


def warmup_insightface_detect(app: Any | None = None) -> None:
    """Run dummy detection so the first real request avoids cold-start latency."""
    target = app if app is not None else _insightface_app
    if target is None:
        logger.warning("InsightFace warmup skipped — model not loaded")
        return

    dummy = np.zeros(WARMUP_IMAGE_SIZE + (3,), dtype=np.uint8)
    target.get(dummy)
    logger.info("InsightFace buffalo_l detect warmup complete on %s", _device_label)


def get_insightface_app() -> Any | None:
    """Return the process-wide FaceAnalysis instance loaded at startup."""
    return _insightface_app


def get_insightface_device() -> str:
    """Return device label used when the detect model was loaded."""
    return _device_label


def shutdown_insightface() -> None:
    """Release InsightFace reference on app shutdown."""
    global _insightface_app
    _insightface_app = None
