"""Face crop preprocessing for MiniFASNetV2 — SFAS CropImage (MODELS.md §3.3)."""

from __future__ import annotations

import os

import cv2
import numpy as np

DEFAULT_OUTPUT_SIZE = 80


def parse_anti_spoof_model_name(
    model_path: str,
) -> tuple[int, int, float | None]:
    """Parse SFAS weight filename, e.g. ``2.7_80x80_MiniFASNetV2.pth`` → (80, 80, 2.7)."""
    model_name = os.path.basename(model_path)
    info = model_name.split("_")[0:-1]
    if len(info) < 2:
        raise ValueError(f"Unrecognized anti-spoof model filename: {model_name}")
    height_str, width_str = info[-1].split("x")
    height = int(height_str)
    width = int(width_str)
    scale = None if info[0] == "org" else float(info[0])
    return height, width, scale


def insightface_bbox_to_xywh(
    bbox: tuple[float, float, float, float],
) -> tuple[int, int, int, int]:
    """Convert InsightFace ``(x1, y1, x2, y2)`` to SFAS ``[x, y, width, height]``."""
    x1, y1, x2, y2 = bbox
    width = max(1, int(round(x2 - x1)))
    height = max(1, int(round(y2 - y1)))
    return int(round(x1)), int(round(y1)), width, height


class CropImage:
    """Vendored from Silent-Face-Anti-Spoofing ``src/generate_patches.py``."""

    @staticmethod
    def _get_new_box(
        src_w: int,
        src_h: int,
        bbox: tuple[int, int, int, int],
        scale: float,
    ) -> tuple[int, int, int, int]:
        x, y, box_w, box_h = bbox
        scale = min((src_h - 1) / box_h, min((src_w - 1) / box_w, scale))

        new_width = box_w * scale
        new_height = box_h * scale
        center_x, center_y = box_w / 2 + x, box_h / 2 + y

        left_top_x = center_x - new_width / 2
        left_top_y = center_y - new_height / 2
        right_bottom_x = center_x + new_width / 2
        right_bottom_y = center_y + new_height / 2

        if left_top_x < 0:
            right_bottom_x -= left_top_x
            left_top_x = 0

        if left_top_y < 0:
            right_bottom_y -= left_top_y
            left_top_y = 0

        if right_bottom_x > src_w - 1:
            left_top_x -= right_bottom_x - src_w + 1
            right_bottom_x = src_w - 1

        if right_bottom_y > src_h - 1:
            left_top_y -= right_bottom_y - src_h + 1
            right_bottom_y = src_h - 1

        return int(left_top_x), int(left_top_y), int(right_bottom_x), int(right_bottom_y)

    def crop(
        self,
        org_img: np.ndarray,
        bbox: tuple[int, int, int, int],
        scale: float,
        out_w: int,
        out_h: int,
        *,
        crop: bool = True,
    ) -> np.ndarray:
        if not crop:
            return cv2.resize(org_img, (out_w, out_h))

        src_h, src_w = org_img.shape[:2]
        left_top_x, left_top_y, right_bottom_x, right_bottom_y = self._get_new_box(
            src_w, src_h, bbox, scale
        )
        patch = org_img[left_top_y : right_bottom_y + 1, left_top_x : right_bottom_x + 1]
        return cv2.resize(patch, (out_w, out_h))


_cropper = CropImage()


def crop_face_for_anti_spoof(
    image_rgb: np.ndarray,
    bbox_xyxy: tuple[float, float, float, float],
    *,
    scale: float,
    output_size: int = DEFAULT_OUTPUT_SIZE,
) -> np.ndarray:
    """Crop face for MiniFASNetV2; returns **BGR** uint8 patch (SFAS / OpenCV convention)."""
    if image_rgb.ndim != 3 or image_rgb.shape[2] != 3:
        raise ValueError("image must be an RGB array with shape (H, W, 3)")
    if image_rgb.dtype != np.uint8:
        raise ValueError("image must have dtype uint8")

    image_bgr = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR)
    bbox_xywh = insightface_bbox_to_xywh(bbox_xyxy)
    return _cropper.crop(
        image_bgr,
        bbox_xywh,
        scale,
        output_size,
        output_size,
        crop=True,
    )
