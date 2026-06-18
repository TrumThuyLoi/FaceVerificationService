"""MiniFASNetV2 anti-spoof load and warmup at startup (PLAN Phase 4 — 4.1)."""

from __future__ import annotations

import logging
import os
from collections import OrderedDict
from typing import TYPE_CHECKING, Any

import torch

from app.core.config import Settings, get_settings
from app.core.device import resolve_device
from app.core.minifasnet import build_minifasnet_v2

if TYPE_CHECKING:
    from app.core.minifasnet import MiniFASNet

logger = logging.getLogger(__name__)

WARMUP_INPUT_SIZE = (80, 80)
DEFAULT_MODEL_FILENAME = "2.7_80x80_MiniFASNetV2.pth"

_anti_spoof_model: MiniFASNet | None = None
_device_label: str = "cpu"


def _conv6_kernel(height: int, width: int) -> tuple[int, int]:
    """Match Silent-Face-Anti-Spoofing get_kernel()."""
    return ((height + 15) // 16, (width + 15) // 16)


def _parse_model_spec(model_path: str) -> tuple[int, int, tuple[int, int]]:
    """Return (height, width, conv6_kernel) from weight filename."""
    model_name = os.path.basename(model_path)
    info = model_name.split("_")[0:-1]
    height_str, width_str = info[-1].split("x")
    height = int(height_str)
    width = int(width_str)
    return height, width, _conv6_kernel(height, width)


def _build_model(*, conv6_kernel: tuple[int, int]) -> Any:
    """Construct MiniFASNetV2 (separate helper for unit-test patching)."""
    return build_minifasnet_v2(conv6_kernel=conv6_kernel)


def _load_state_dict(model: Any, weights_path: str, device: torch.device) -> None:
    state_dict = torch.load(weights_path, map_location=device, weights_only=True)
    first_key = next(iter(state_dict))
    if first_key.startswith("module."):
        stripped = OrderedDict(
            (key[7:], value) for key, value in state_dict.items()
        )
        model.load_state_dict(stripped)
    else:
        model.load_state_dict(state_dict)


def load_anti_spoof_model(settings: Settings | None = None) -> Any | None:
    """Load MiniFASNetV2 on CPU; skip gracefully when weights are missing."""
    global _anti_spoof_model, _device_label

    s = settings or get_settings()
    _device_label = resolve_device()
    weights_path = s.anti_spoof_model_path

    if not os.path.isfile(weights_path):
        logger.warning(
            "MiniFASNetV2 anti-spoof weights not found at %s — skipping model load",
            weights_path,
        )
        _anti_spoof_model = None
        return None

    if _anti_spoof_model is not None:
        return _anti_spoof_model

    height, width, conv6_kernel = _parse_model_spec(weights_path)
    device = torch.device(_device_label)

    logger.info(
        "Loading MiniFASNetV2 from %s (device=%s, input=%dx%d, conv6_kernel=%s)",
        weights_path,
        _device_label,
        height,
        width,
        conv6_kernel,
    )

    try:
        model = _build_model(conv6_kernel=conv6_kernel)
        _load_state_dict(model, weights_path, device)
        model.to(device)
        model.eval()
    except Exception:
        logger.exception("Failed to load MiniFASNetV2 anti-spoof model")
        raise

    _anti_spoof_model = model
    logger.info("MiniFASNetV2 anti-spoof ready on %s", _device_label)
    return model


def warmup_anti_spoof_model(model: Any | None = None) -> None:
    """Run dummy forward pass to avoid cold-start latency on first request."""
    target = model if model is not None else _anti_spoof_model
    if target is None:
        logger.warning("MiniFASNetV2 warmup skipped — model not loaded")
        return

    device = torch.device(_device_label)
    dummy = torch.zeros((1, 3, *WARMUP_INPUT_SIZE), dtype=torch.float32, device=device)
    with torch.no_grad():
        target(dummy)
    logger.info("MiniFASNetV2 anti-spoof warmup complete on %s", _device_label)


def get_anti_spoof_model() -> Any | None:
    """Return the process-wide MiniFASNetV2 instance loaded at startup."""
    return _anti_spoof_model


def get_anti_spoof_device() -> str:
    """Return device label used when the anti-spoof model was loaded."""
    return _device_label


def shutdown_anti_spoof_model() -> None:
    """Release anti-spoof model reference on app shutdown."""
    global _anti_spoof_model
    _anti_spoof_model = None
