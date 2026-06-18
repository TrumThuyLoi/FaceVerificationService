#!/usr/bin/env python3
"""Compare anti-spoof inference: this repo vs upstream Silent-Face-Anti-Spoofing.

Default image: tests/fixtures/images/verify_face.jpg

Usage:
    python scripts/compare_anti_spoof.py
    python scripts/compare_anti_spoof.py --image path/to/photo.jpg
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

REPO_ROOT = Path(__file__).resolve().parents[1]
SFAS_ROOT = REPO_ROOT / "third_party" / "Silent-Face-Anti-Spoofing"
DEFAULT_IMAGE = REPO_ROOT / "tests" / "fixtures" / "images" / "verify_face.jpg"
DEFAULT_MODEL = REPO_ROOT / "models" / "anti_spoofing" / "2.7_80x80_MiniFASNetV2.pth"
SFAS_MODEL_DIR = SFAS_ROOT / "resources" / "anti_spoof_models"
LIVE_CLASS_INDEX = 1
DEFAULT_THRESHOLD = 0.3

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@dataclass(frozen=True)
class AntiSpoofResult:
    name: str
    detector: str
    bbox: tuple | list
    model: str
    softmax: np.ndarray
    live_score: float
    argmax: int
    verdict_argmax: str
    verdict_threshold: str

    def format_block(self) -> str:
        spoof_sum = float(self.softmax[0] + self.softmax[2])
        lines = [
            f"--- {self.name} ---",
            f"  detector : {self.detector}",
            f"  bbox     : {self.bbox}",
            f"  model    : {self.model}",
            f"  softmax  : [{self.softmax[0]:.4f}, {self.softmax[1]:.4f}, {self.softmax[2]:.4f}]  (class 0/1/2)",
            f"  live_score (p1)     : {self.live_score:.6f}",
            f"  spoof_sum (p0+p2) : {spoof_sum:.6f}",
            f"  argmax              : {self.argmax}",
            f"  verdict (argmax==1) : {self.verdict_argmax}",
            f"  verdict (p1>={DEFAULT_THRESHOLD}) : {self.verdict_threshold}",
        ]
        return "\n".join(lines)


def _verdicts(probs: np.ndarray) -> tuple[str, str]:
    live_score = float(probs[LIVE_CLASS_INDEX])
    argmax = int(np.argmax(probs))
    by_argmax = "LIVE" if argmax == LIVE_CLASS_INDEX else "SPOOF"
    by_threshold = "LIVE" if live_score >= DEFAULT_THRESHOLD else "SPOOF"
    return by_argmax, by_threshold


def _load_rgb(image_path: Path) -> np.ndarray:
    bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise FileNotFoundError(f"Cannot read image: {image_path}")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _run_our_pipeline(image_rgb: np.ndarray, model_path: Path) -> AntiSpoofResult:
    from app.core.anti_spoof_loader import (
        load_anti_spoof_model,
        shutdown_anti_spoof_model,
        warmup_anti_spoof_model,
    )
    from app.core.config import get_settings
    from app.core.insightface_loader import (
        load_insightface_detect,
        shutdown_insightface,
        warmup_insightface_detect,
    )
    from app.services.anti_spoofing import AntiSpoofing
    from app.services.face_detector import FaceDetector
    from app.utils.anti_spoof_crop import crop_face_for_anti_spoof, parse_anti_spoof_model_name

    settings = get_settings()
    shutdown_insightface()
    shutdown_anti_spoof_model()

    app = load_insightface_detect(settings)
    if app is None:
        raise RuntimeError("InsightFace not loaded — run: python scripts/fetch_models.py")
    warmup_insightface_detect(app)

    model = load_anti_spoof_model(settings)
    if model is None:
        raise RuntimeError(f"MiniFASNetV2 not loaded — missing weight at {model_path}")
    warmup_anti_spoof_model(model)

    face = FaceDetector(insightface_app=app).detect_largest(image_rgb)
    anti_spoof = AntiSpoofing(model=model, model_path=str(model_path))
    live_score = anti_spoof.score_face(image_rgb, face)

    _, _, scale = parse_anti_spoof_model_name(str(model_path))
    crop_bgr = crop_face_for_anti_spoof(image_rgb, face.bbox, scale=scale)  # type: ignore[arg-type]
    tensor = torch.from_numpy(crop_bgr.astype(np.float32)).permute(2, 0, 1).unsqueeze(0)
    with torch.no_grad():
        probs = F.softmax(model(tensor), dim=1).cpu().numpy()[0]

    by_argmax, by_threshold = _verdicts(probs)
    shutdown_insightface()
    shutdown_anti_spoof_model()

    return AntiSpoofResult(
        name="Our pipeline",
        detector="InsightFace buffalo_l",
        bbox=tuple(round(v, 1) for v in face.bbox),
        model=model_path.name,
        softmax=probs,
        live_score=live_score,
        argmax=int(np.argmax(probs)),
        verdict_argmax=by_argmax,
        verdict_threshold=by_threshold,
    )


def _run_sfas(
    image_bgr: np.ndarray,
    *,
    label: str,
    detector_label: str,
    bbox_xywh: list[int],
    model_paths: list[Path],
    ensemble: bool,
) -> AntiSpoofResult:
    if not SFAS_ROOT.is_dir():
        raise RuntimeError(f"Upstream repo not found: {SFAS_ROOT}")

    sfas_path = str(SFAS_ROOT)
    if sfas_path not in sys.path:
        sys.path.insert(0, sfas_path)

    cwd = os.getcwd()
    os.chdir(SFAS_ROOT)
    try:
        from src.anti_spoof_predict import AntiSpoofPredict
        from src.generate_patches import CropImage
        from src.utility import parse_model_name

        predictor = AntiSpoofPredict(device_id=0)
        cropper = CropImage()

        prediction = np.zeros((1, 3), dtype=np.float64)
        used_models: list[str] = []

        for model_path in model_paths:
            model_name = model_path.name
            h_input, w_input, _model_type, scale = parse_model_name(model_name)
            param = {
                "org_img": image_bgr,
                "bbox": bbox_xywh,
                "scale": scale,
                "out_w": w_input,
                "out_h": h_input,
                "crop": scale is not None,
            }
            patch = cropper.crop(**param)
            prediction += predictor.predict(patch, str(model_path))
            used_models.append(model_name)

        probs = prediction[0]
        if ensemble and len(used_models) > 1:
            model_label = f"ensemble ({len(used_models)}): {', '.join(used_models)} (summed softmax, may exceed 1.0)"
        elif used_models:
            model_label = used_models[0]
        else:
            model_label = "(none)"

        live_score = float(probs[LIVE_CLASS_INDEX])
        by_argmax, by_threshold = _verdicts(probs)

        return AntiSpoofResult(
            name=label,
            detector=detector_label,
            bbox=bbox_xywh,
            model=model_label,
            softmax=probs,
            live_score=live_score,
            argmax=int(np.argmax(probs)),
            verdict_argmax=by_argmax,
            verdict_threshold=by_threshold,
        )
    finally:
        os.chdir(cwd)


def _sfas_retinaface_bbox(image_bgr: np.ndarray) -> list[int]:
    sfas_path = str(SFAS_ROOT)
    if sfas_path not in sys.path:
        sys.path.insert(0, sfas_path)

    cwd = os.getcwd()
    os.chdir(SFAS_ROOT)
    try:
        from src.anti_spoof_predict import AntiSpoofPredict

        predictor = AntiSpoofPredict(device_id=0)
        return predictor.get_bbox(image_bgr)
    finally:
        os.chdir(cwd)


def _insightface_bbox_xywh(image_rgb: np.ndarray) -> tuple[list[int], tuple[float, float, float, float]]:
    from app.core.config import get_settings
    from app.core.insightface_loader import (
        load_insightface_detect,
        shutdown_insightface,
        warmup_insightface_detect,
    )
    from app.services.face_detector import FaceDetector
    from app.utils.anti_spoof_crop import insightface_bbox_to_xywh

    settings = get_settings()
    shutdown_insightface()
    app = load_insightface_detect(settings)
    if app is None:
        raise RuntimeError("InsightFace not loaded — run: python scripts/fetch_models.py")
    warmup_insightface_detect(app)

    face = FaceDetector(insightface_app=app).detect_largest(image_rgb)
    xywh = insightface_bbox_to_xywh(face.bbox)
    shutdown_insightface()
    return list(xywh), tuple(round(v, 1) for v in face.bbox)


def _resolve_model_paths(single_only: bool) -> list[Path]:
    if single_only:
        if DEFAULT_MODEL.is_file():
            return [DEFAULT_MODEL]
        candidate = SFAS_MODEL_DIR / "2.7_80x80_MiniFASNetV2.pth"
        if candidate.is_file():
            return [candidate]
        raise FileNotFoundError(f"Missing weight: {DEFAULT_MODEL}")

    models = sorted(SFAS_MODEL_DIR.glob("*.pth"))
    if not models:
        raise FileNotFoundError(f"No .pth files in {SFAS_MODEL_DIR}")
    return models


def _print_summary(results: list[AntiSpoofResult]) -> None:
    print("\n=== Summary ===")
    header = f"{'Pipeline':<42} {'live_score':>12} {'argmax':>8} {'verdict':>8}"
    print(header)
    print("-" * len(header))
    for result in results:
        print(
            f"{result.name:<42} {result.live_score:>12.6f} {result.argmax:>8} "
            f"{result.verdict_argmax:>8}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare anti-spoof: our repo vs upstream SFAS")
    parser.add_argument(
        "--image",
        type=Path,
        default=DEFAULT_IMAGE,
        help=f"Image path (default: {DEFAULT_IMAGE.relative_to(REPO_ROOT)})",
    )
    args = parser.parse_args()
    image_path = args.image.resolve()

    if not image_path.is_file():
        print(f"ERROR: image not found: {image_path}", file=sys.stderr)
        return 1
    if not DEFAULT_MODEL.is_file() and not any(SFAS_MODEL_DIR.glob("*.pth")):
        print(
            "ERROR: no anti-spoof weights — run: python scripts/fetch_models.py",
            file=sys.stderr,
        )
        return 1

    image_rgb = _load_rgb(image_path)
    image_bgr = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR)
    height, width = image_rgb.shape[:2]

    print("=== Anti-spoof comparison ===")
    print(f"Image  : {image_path}")
    print(f"Size   : {width}x{height} (RGB)")
    print(f"SFAS   : {SFAS_ROOT}")
    print(f"Threshold (our gate): ANTI_SPOOF_THRESHOLD={DEFAULT_THRESHOLD}")

    results: list[AntiSpoofResult] = []

    try:
        our = _run_our_pipeline(image_rgb, DEFAULT_MODEL)
        results.append(our)
        print("\n" + our.format_block())
    except Exception as exc:
        print(f"\nERROR (our pipeline): {exc}", file=sys.stderr)
        return 1

    try:
        insight_xywh, insight_xyxy = _insightface_bbox_xywh(image_rgb)
        retina_xywh = _sfas_retinaface_bbox(image_bgr)
    except Exception as exc:
        print(f"\nERROR (detectors): {exc}", file=sys.stderr)
        return 1

    print("\n=== Detector bboxes ===")
    print(f"  InsightFace (x1,y1,x2,y2): {insight_xyxy}")
    print(f"  InsightFace → SFAS [x,y,w,h]: {insight_xywh}")
    print(f"  RetinaFace  [x,y,w,h]       : {retina_xywh}")

    single_model = _resolve_model_paths(single_only=True)
    ensemble_models = _resolve_model_paths(single_only=False)

    sfas_runs = [
        (
            "Upstream SFAS (RetinaFace + ensemble)",
            "RetinaFace Caffe (SFAS Detection)",
            retina_xywh,
            ensemble_models,
            True,
        ),
        (
            "Upstream SFAS (RetinaFace + 2.7 only)",
            "RetinaFace Caffe (SFAS Detection)",
            retina_xywh,
            single_model,
            False,
        ),
        (
            "Upstream SFAS (InsightFace bbox + 2.7 only)",
            "InsightFace bbox fed to SFAS CropImage",
            insight_xywh,
            single_model,
            False,
        ),
    ]

    for label, detector, bbox, models, ensemble in sfas_runs:
        try:
            result = _run_sfas(
                image_bgr,
                label=label,
                detector_label=detector,
                bbox_xywh=bbox,
                model_paths=models,
                ensemble=ensemble,
            )
            results.append(result)
            print("\n" + result.format_block())
        except Exception as exc:
            print(f"\nERROR ({label}): {exc}", file=sys.stderr)

    _print_summary(results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
