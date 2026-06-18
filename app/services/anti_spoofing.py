"""MiniFASNetV2 anti-spoof inference service (PLAN Phase 4 — 4.2)."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

from app.core.anti_spoof_loader import get_anti_spoof_device, get_anti_spoof_model
from app.core.config import get_settings
from app.services.face_detector import FaceDetection
from app.utils.anti_spoof_crop import (
    DEFAULT_OUTPUT_SIZE,
    crop_face_for_anti_spoof,
    parse_anti_spoof_model_name,
)

logger = logging.getLogger(__name__)

# Upstream Silent-Face-Anti-Spoofing: index 1 = live / real face.
LIVE_CLASS_INDEX = 1


class AntiSpoofingNotLoadedError(RuntimeError):
    """Raised when scoring is called but MiniFASNetV2 was not loaded at startup."""


class AntiSpoofing:
    """Score face liveness from a full RGB image and detector bbox."""

    def __init__(
        self,
        model: Any | None = None,
        *,
        model_path: str | None = None,
        crop_scale: float | None = None,
        output_size: int | None = None,
    ) -> None:
        self._model = model if model is not None else get_anti_spoof_model()
        self._device = torch.device(get_anti_spoof_device())

        resolved_path = model_path or get_settings().anti_spoof_model_path
        parsed_height, parsed_width, parsed_scale = parse_anti_spoof_model_name(resolved_path)
        if parsed_height != parsed_width:
            raise ValueError(
                f"MiniFASNetV2 expects square input; got {parsed_height}x{parsed_width}"
            )

        self._output_size = output_size if output_size is not None else parsed_height
        self._crop_scale = crop_scale if crop_scale is not None else parsed_scale
        if self._crop_scale is None:
            raise ValueError(
                f"Anti-spoof model {resolved_path!r} has no crop scale (org_* weights unsupported)"
            )

    def score(
        self,
        image: np.ndarray,
        bbox: tuple[float, float, float, float],
    ) -> float:
        """Return live_score ∈ [0, 1] — higher means more likely live."""
        if self._model is None:
            raise AntiSpoofingNotLoadedError(
                "MiniFASNetV2 anti-spoof model is not loaded — check ANTI_SPOOF_MODEL_PATH"
            )
        self._validate_image(image)
        if len(bbox) != 4:
            raise ValueError("bbox must contain four coordinates (x1, y1, x2, y2)")

        crop_bgr = crop_face_for_anti_spoof(
            image,
            bbox,
            scale=self._crop_scale,
            output_size=self._output_size,
        )
        tensor = self._to_model_tensor(crop_bgr)

        with torch.no_grad():
            logits = self._model(tensor)
            probabilities = F.softmax(logits, dim=1).cpu().numpy()[0]

        live_score = float(probabilities[LIVE_CLASS_INDEX])
        logger.debug(
            "AntiSpoofing live_score=%.4f (crop_scale=%.1f)",
            live_score,
            self._crop_scale,
        )
        return live_score

    def score_face(self, image: np.ndarray, face: FaceDetection) -> float:
        """Score liveness for a detected face."""
        return self.score(image, face.bbox)

    @staticmethod
    def _to_model_tensor(crop_bgr: np.ndarray) -> torch.Tensor:
        # SFAS ToTensor: float32 in [0, 255] — upstream does not divide by 255.
        tensor = torch.from_numpy(crop_bgr.astype(np.float32)).permute(2, 0, 1).unsqueeze(0)
        return tensor.to(torch.device(get_anti_spoof_device()))

    @staticmethod
    def _validate_image(image: np.ndarray) -> None:
        if not isinstance(image, np.ndarray):
            raise TypeError("image must be a numpy.ndarray")
        if image.dtype != np.uint8:
            raise ValueError("image must have dtype uint8")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must be an RGB array with shape (H, W, 3)")
