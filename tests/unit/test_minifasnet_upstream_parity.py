"""Regression: our MiniFASNetV2 + tensor prep match SFAS upstream (third_party)."""

from __future__ import annotations

import os
import sys
from collections import OrderedDict
from pathlib import Path

import cv2
import numpy as np
import pytest
import torch
import torch.nn.functional as F

REPO_ROOT = Path(__file__).resolve().parents[2]
SFAS_ROOT = REPO_ROOT / "third_party" / "Silent-Face-Anti-Spoofing"
DEFAULT_WEIGHT = REPO_ROOT / "models" / "anti_spoofing" / "2.7_80x80_MiniFASNetV2.pth"
VERIFY_FACE = REPO_ROOT / "tests" / "fixtures" / "images" / "verify_face.jpg"
# Fixed InsightFace bbox on verify_face.jpg (stable reference for parity).
REFERENCE_BBOX_XYWH = [133, 153, 205, 268]
SOFTMAX_ATOL = 1e-4


pytestmark = pytest.mark.unit


def _require_sfas_upstream() -> None:
    if not SFAS_ROOT.is_dir():
        pytest.skip(f"SFAS upstream not found: {SFAS_ROOT}")
    if not DEFAULT_WEIGHT.is_file():
        pytest.skip(f"Anti-spoof weight missing: {DEFAULT_WEIGHT}")


def _strip_module_prefix(state_dict: dict[str, torch.Tensor]) -> dict[str, torch.Tensor]:
    first_key = next(iter(state_dict))
    if first_key.startswith("module."):
        return OrderedDict((key[7:], value) for key, value in state_dict.items())
    return state_dict


def _conv6_kernel(height: int, width: int) -> tuple[int, int]:
    return ((height + 15) // 16, (width + 15) // 16)


def _load_upstream_minifasnet_v2() -> torch.nn.Module:
    sfas_path = str(SFAS_ROOT)
    if sfas_path not in sys.path:
        sys.path.insert(0, sfas_path)
    from src.model_lib.MiniFASNet import MiniFASNetV2

    kernel = _conv6_kernel(80, 80)
    model = MiniFASNetV2(conv6_kernel=kernel)
    state_dict = _strip_module_prefix(
        torch.load(DEFAULT_WEIGHT, map_location="cpu", weights_only=True)
    )
    model.load_state_dict(state_dict)
    model.eval()
    return model


def _reference_crop_bgr() -> np.ndarray:
    from app.utils.anti_spoof_crop import CropImage

    bgr = cv2.imread(str(VERIFY_FACE), cv2.IMREAD_COLOR)
    assert bgr is not None
    return CropImage().crop(bgr, REFERENCE_BBOX_XYWH, 2.7, 80, 80)


def _sfas_to_tensor(crop_bgr: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(crop_bgr.astype(np.float32)).permute(2, 0, 1).unsqueeze(0)


def _upstream_predict_probs_cpu(crop_bgr: np.ndarray) -> np.ndarray:
    """SFAS AntiSpoofPredict on CPU — matches Docker/production inference device."""
    sfas_path = str(SFAS_ROOT)
    if sfas_path not in sys.path:
        sys.path.insert(0, sfas_path)

    cwd = os.getcwd()
    os.chdir(SFAS_ROOT)
    try:
        from src.anti_spoof_predict import AntiSpoofPredict

        predictor = AntiSpoofPredict(device_id=0)
        predictor.device = torch.device("cpu")
        return predictor.predict(crop_bgr, str(DEFAULT_WEIGHT))[0]
    finally:
        os.chdir(cwd)


def test_minifasnet_v2_softmax_matches_upstream_on_reference_crop() -> None:
    _require_sfas_upstream()

    from app.core.minifasnet import build_minifasnet_v2

    crop_bgr = _reference_crop_bgr()
    tensor = _sfas_to_tensor(crop_bgr)

    upstream = _load_upstream_minifasnet_v2()
    ours = build_minifasnet_v2(conv6_kernel=_conv6_kernel(80, 80))
    ours.load_state_dict(_strip_module_prefix(torch.load(DEFAULT_WEIGHT, map_location="cpu", weights_only=True)))
    ours.eval()

    with torch.no_grad():
        upstream_probs = F.softmax(upstream(tensor), dim=1).cpu().numpy()[0]
        our_probs = F.softmax(ours(tensor), dim=1).cpu().numpy()[0]

    assert np.allclose(upstream_probs, our_probs, atol=SOFTMAX_ATOL)
    assert int(np.argmax(our_probs)) == 1


def test_anti_spoofing_service_matches_upstream_on_reference_crop() -> None:
    _require_sfas_upstream()

    from app.core.anti_spoof_loader import load_anti_spoof_model, shutdown_anti_spoof_model
    from app.core.config import get_settings
    from app.services.anti_spoofing import AntiSpoofing

    shutdown_anti_spoof_model()
    model = load_anti_spoof_model(get_settings())
    assert model is not None

    crop_bgr = _reference_crop_bgr()
    bbox_xyxy = (
        float(REFERENCE_BBOX_XYWH[0]),
        float(REFERENCE_BBOX_XYWH[1]),
        float(REFERENCE_BBOX_XYWH[0] + REFERENCE_BBOX_XYWH[2]),
        float(REFERENCE_BBOX_XYWH[1] + REFERENCE_BBOX_XYWH[3]),
    )
    image_rgb = cv2.cvtColor(cv2.imread(str(VERIFY_FACE), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)

    service = AntiSpoofing(model=model, model_path=str(DEFAULT_WEIGHT))
    live_score = service.score(image_rgb, bbox_xyxy)

    upstream_probs = _upstream_predict_probs_cpu(crop_bgr)

    upstream = _load_upstream_minifasnet_v2()

    with torch.no_grad():
        tensor_probs = F.softmax(upstream(_sfas_to_tensor(crop_bgr)), dim=1).cpu().numpy()[0]

    assert np.isclose(live_score, tensor_probs[1], atol=SOFTMAX_ATOL)
    assert np.allclose(tensor_probs, upstream_probs, atol=SOFTMAX_ATOL)
    assert live_score >= 0.3

    shutdown_anti_spoof_model()
