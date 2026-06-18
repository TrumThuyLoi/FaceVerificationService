"""InsightFace buffalo_l recognition (ArcFace) load and warmup at startup (PLAN Phase 5 — 5.2)."""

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
    from insightface.model_zoo.arcface_onnx import ArcFaceONNX

logger = logging.getLogger(__name__)

RECOGNITION_WEIGHT = "w600k_r50.onnx"
WARMUP_ALIGNED_SIZE = 112
EMBEDDING_DIM = 512
ONNX_PROVIDERS_CPU = ["CPUExecutionProvider"]

_insightface_embedder: ArcFaceONNX | None = None
_device_label: str = "cpu"


def _onnx_providers() -> list[str]:
    """ONNX Runtime providers — CPU-only (ADR-1)."""
    return list(ONNX_PROVIDERS_CPU)


def _embedder_weights_path(settings: Settings) -> str:
    return os.path.join(settings.insightface_buffalo_l_path, RECOGNITION_WEIGHT)


def _build_embedder_model(*, model_file: str, providers: list[str]) -> Any:
    """Construct ArcFace recognition model (separate helper for unit-test patching)."""
    from insightface.model_zoo import get_model

    return get_model(model_file, providers=providers)


def load_insightface_embedder(settings: Settings | None = None) -> Any | None:
    """Load buffalo_l ArcFace embedder (w600k_r50) on CPU."""
    global _insightface_embedder, _device_label

    s = settings or get_settings()
    _device_label = resolve_device()
    weights_path = _embedder_weights_path(s)

    if not os.path.isfile(weights_path):
        logger.warning(
            "InsightFace buffalo_l embedder weights not found at %s — skipping model load",
            weights_path,
        )
        _insightface_embedder = None
        return None

    if _insightface_embedder is not None:
        return _insightface_embedder

    ensure_insightface_sdk_symlink(Path(s.insightface_buffalo_l_path))
    providers = _onnx_providers()

    logger.info(
        "Loading InsightFace buffalo_l embedder from %s (device=%s, providers=%s)",
        weights_path,
        _device_label,
        providers,
    )

    try:
        model = _build_embedder_model(model_file=weights_path, providers=providers)
        model.prepare(ctx_id=-1)
    except Exception:
        logger.exception("Failed to load InsightFace buffalo_l embedder model")
        raise

    _insightface_embedder = model
    logger.info(
        "InsightFace buffalo_l embedder ready on %s (dim=%d)",
        _device_label,
        EMBEDDING_DIM,
    )
    return model


def warmup_insightface_embedder(model: Any | None = None) -> None:
    """Run dummy embedding inference to avoid cold-start latency on first request."""
    target = model if model is not None else _insightface_embedder
    if target is None:
        logger.warning("InsightFace embedder warmup skipped — model not loaded")
        return

    dummy = np.zeros(
        (WARMUP_ALIGNED_SIZE, WARMUP_ALIGNED_SIZE, 3),
        dtype=np.uint8,
    )
    target.get_feat(dummy)
    logger.info("InsightFace buffalo_l embedder warmup complete on %s", _device_label)


def get_insightface_embedder() -> Any | None:
    """Return the process-wide ArcFace embedder instance loaded at startup."""
    return _insightface_embedder


def get_insightface_embedder_device() -> str:
    """Return device label used when the embedder model was loaded."""
    return _device_label


def shutdown_insightface_embedder() -> None:
    """Release embedder reference on app shutdown."""
    global _insightface_embedder
    _insightface_embedder = None
