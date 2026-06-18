#!/usr/bin/env python3
"""Build data/manifest.csv from CFBD — phase 1 (reference + probe_live only)."""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.core.insightface_loader import load_insightface_detect, shutdown_insightface, warmup_insightface_detect
from app.services.face_detector import FaceDetector, NoFaceDetectedError
from tests.datasets.cfbd import (
    image_path_repo_relative,
    image_paths_for_model,
    is_dataset_available,
    iter_model_ids,
    load_rgb_image,
)

MANIFEST_COLUMNS = ("identity", "role", "path", "source_path", "attack", "driver_id", "notes")
DEFAULT_OUTPUT = ROOT / "data" / "manifest.csv"


@dataclass(frozen=True)
class ReferencePick:
    path: Path
    confidence: float
    bbox_area: float


def _bbox_area(face) -> float:
    x1, y1, x2, y2 = face.bbox
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def _pick_reference(detector: FaceDetector, images: list[Path]) -> ReferencePick:
    best: ReferencePick | None = None
    for path in images:
        try:
            face = detector.detect_largest(load_rgb_image(path))
        except NoFaceDetectedError:
            continue
        candidate = ReferencePick(path=path, confidence=face.confidence, bbox_area=_bbox_area(face))
        if best is None:
            best = candidate
            continue
        if candidate.confidence > best.confidence or (
            candidate.confidence == best.confidence and candidate.bbox_area > best.bbox_area
        ):
            best = candidate
    if best is None:
        raise RuntimeError(f"No detectable face among {len(images)} images")
    return best


def build_rows(detector: FaceDetector) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for model_id in iter_model_ids():
        images = image_paths_for_model(model_id)
        if not images:
            continue
        reference = _pick_reference(detector, images)
        rows.append(
            {
                "identity": model_id,
                "role": "reference",
                "path": image_path_repo_relative(reference.path),
                "source_path": "",
                "attack": "",
                "driver_id": "",
                "notes": (
                    f"selected_by=max_det_confidence;det_conf={reference.confidence:.4f}"
                ),
            }
        )
        for path in images:
            if path == reference.path:
                continue
            rows.append(
                {
                    "identity": model_id,
                    "role": "probe_live",
                    "path": image_path_repo_relative(path),
                    "source_path": "",
                    "attack": "",
                    "driver_id": "",
                    "notes": "",
                }
            )
    return rows


def write_manifest(rows: list[dict[str, str]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build CFBD manifest (reference + probe_live).")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output CSV path (default: {DEFAULT_OUTPUT.relative_to(ROOT)})",
    )
    args = parser.parse_args()

    if not is_dataset_available():
        raise SystemExit(
            "CFBD not found — extract OSF archive to data/CFBD/ (Stimuli/) "
            "or set DATASET_CFBD_PATH"
        )

    shutdown_insightface()
    app = load_insightface_detect(get_settings())
    if app is None:
        raise SystemExit("InsightFace not loaded — run: python scripts/fetch_models.py")
    warmup_insightface_detect(app)
    detector = FaceDetector(insightface_app=app)

    try:
        rows = build_rows(detector)
    finally:
        shutdown_insightface()

    if not rows:
        raise SystemExit("No manifest rows generated")

    write_manifest(rows, args.output)
    model_count = len({row["identity"] for row in rows})
    print(f"Wrote {args.output} ({len(rows)} rows: {model_count} models)")


if __name__ == "__main__":
    main()
