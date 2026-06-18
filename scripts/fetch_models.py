#!/usr/bin/env python3
"""Download AI model weights into models/ (one-time, needs network)."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.paths import ensure_insightface_sdk_symlink  # noqa: E402

MODEL_ROOT = REPO_ROOT / "models" / "insightface"
NESTED_PACK_DIR = MODEL_ROOT / "models" / "buffalo_l"
PACK_DIR = MODEL_ROOT / "buffalo_l"
DETECTOR_WEIGHT = "det_10g.onnx"

ANTI_SPOOF_DIR = REPO_ROOT / "models" / "anti_spoofing"
ANTI_SPOOF_FILENAME = "2.7_80x80_MiniFASNetV2.pth"
ANTI_SPOOF_URL = (
    "https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/raw/master/"
    f"resources/anti_spoof_models/{ANTI_SPOOF_FILENAME}"
)


def _relocate_nested_to_flat() -> None:
    """Move SDK download dir to flat layout when a previous fetch left files nested."""
    if not NESTED_PACK_DIR.is_dir() or NESTED_PACK_DIR.is_symlink():
        return
    if not (NESTED_PACK_DIR / DETECTOR_WEIGHT).is_file():
        return
    if (PACK_DIR / DETECTOR_WEIGHT).is_file():
        return
    PACK_DIR.parent.mkdir(parents=True, exist_ok=True)
    NESTED_PACK_DIR.rename(PACK_DIR)


def fetch_insightface_buffalo_l() -> int:
    _relocate_nested_to_flat()

    weight_path = PACK_DIR / DETECTOR_WEIGHT
    if weight_path.is_file():
        ensure_insightface_sdk_symlink(PACK_DIR)
        print(f"Already present: {weight_path}")
        return 0

    MODEL_ROOT.mkdir(parents=True, exist_ok=True)

    try:
        from insightface.app import FaceAnalysis
    except ImportError:
        print("Install deps first: pip install -r requirements-dev.txt", file=sys.stderr)
        return 1

    print(f"Downloading buffalo_l to {MODEL_ROOT} ...")
    app = FaceAnalysis(name="buffalo_l", root=str(MODEL_ROOT))
    app.prepare(ctx_id=-1, det_size=(640, 640))

    _relocate_nested_to_flat()
    ensure_insightface_sdk_symlink(PACK_DIR)

    if not weight_path.is_file():
        print(f"Download failed — missing {weight_path}", file=sys.stderr)
        return 1

    print(f"OK: {PACK_DIR}")
    return 0


def fetch_anti_spoof_minifasnet_v2() -> int:
    weight_path = ANTI_SPOOF_DIR / ANTI_SPOOF_FILENAME
    if weight_path.is_file():
        print(f"Already present: {weight_path}")
        return 0

    ANTI_SPOOF_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {ANTI_SPOOF_FILENAME} to {ANTI_SPOOF_DIR} ...")
    try:
        urllib.request.urlretrieve(ANTI_SPOOF_URL, weight_path)
    except OSError as exc:
        print(f"Download failed — {exc}", file=sys.stderr)
        return 1

    if not weight_path.is_file():
        print(f"Download failed — missing {weight_path}", file=sys.stderr)
        return 1

    print(f"OK: {weight_path}")
    return 0


def main() -> int:
    rc = fetch_insightface_buffalo_l()
    if rc != 0:
        return rc
    return fetch_anti_spoof_minifasnet_v2()


if __name__ == "__main__":
    raise SystemExit(main())
