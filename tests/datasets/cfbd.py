"""Access helpers for the local ``data/CFBD`` benchmark dataset."""

from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_DIR = REPO_ROOT / "data" / "CFBD"
STIMULI_DIRNAME = "Stimuli"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}

# Stimuli layout: D0001_*.jpg, PD0001_*.jpg, PS0001_*.jpg, S0001_*.jpg → model D0001, PD0001, …
_MODEL_FROM_FILENAME = re.compile(r"^((?:PD|PS|S|D)\d{4})_", re.IGNORECASE)


def dataset_root() -> Path:
    """Return resolved dataset directory (env override or repo default)."""
    override = os.environ.get("DATASET_CFBD_PATH", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return DEFAULT_DATASET_DIR


def stimuli_dir() -> Path:
    """Directory containing CFBD image files (``Stimuli/`` when present)."""
    root = dataset_root()
    stimuli = root / STIMULI_DIRNAME
    if stimuli.is_dir() and _dir_has_images(stimuli):
        return stimuli
    if _dir_has_images(root):
        return root
    return stimuli


def _is_image_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES


def _dir_has_images(path: Path) -> bool:
    if not path.is_dir():
        return False
    return any(_is_image_file(entry) for entry in path.iterdir() if entry.is_file())


def model_id_from_filename(filename: str) -> str | None:
    """Extract full model id from a CFBD image filename (e.g. ``D0001``, ``PD0042``)."""
    match = _MODEL_FROM_FILENAME.match(filename)
    if match is None:
        return None
    return match.group(1).upper()


def identity_key_from_filename(filename: str) -> str | None:
    """Alias for :func:`model_id_from_filename` (manifest column ``identity`` = model)."""
    return model_id_from_filename(filename)


def iter_image_files() -> list[Path]:
    """All image files under ``Stimuli/`` (or dataset root when legacy flat layout)."""
    directory = stimuli_dir()
    if not directory.is_dir():
        return []
    return sorted(entry for entry in directory.iterdir() if _is_image_file(entry))


def iter_model_ids() -> list[str]:
    """Sorted model ids present in the dataset."""
    keys: set[str] = set()
    for path in iter_image_files():
        model_id = model_id_from_filename(path.name)
        if model_id is not None:
            keys.add(model_id)
    return sorted(keys)


def iter_identity_keys() -> list[str]:
    """Sorted model ids — alias kept for integration helpers."""
    return iter_model_ids()


def is_dataset_available() -> bool:
    """True when the dataset contains at least one CFBD image file."""
    return bool(iter_model_ids())


def image_paths_for_model(model_id: str) -> list[Path]:
    """All images for one model (``D0001`` is distinct from ``PD0001``)."""
    normalized = model_id.upper()
    paths: list[Path] = []
    for path in iter_image_files():
        key = model_id_from_filename(path.name)
        if key == normalized:
            paths.append(path)
    return sorted(paths, key=lambda item: item.name)


def image_paths_for_identity(identity_key: str) -> list[Path]:
    """Alias for :func:`image_paths_for_model`."""
    return image_paths_for_model(identity_key)


def image_path_repo_relative(path: Path) -> str:
    """Path relative to repo root (``data/CFBD/Stimuli/...``)."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        pass

    root = dataset_root().resolve()
    stimuli = stimuli_dir().resolve()
    try:
        rel = resolved.relative_to(stimuli)
    except ValueError:
        return f"data/CFBD/{STIMULI_DIRNAME}/{resolved.name}"

    try:
        root_rel = root.relative_to(REPO_ROOT)
    except ValueError:
        root_rel = Path("data") / "CFBD"

    if stimuli == root:
        return (root_rel / rel).as_posix()
    return (root_rel / STIMULI_DIRNAME / rel).as_posix()


def sample_probe_images(*, limit: int = 5) -> list[Path]:
    """Deterministic subset for integration/CI (one image per model)."""
    if limit <= 0:
        return []

    selected: list[Path] = []
    for model_id in iter_model_ids():
        images = image_paths_for_model(model_id)
        if images:
            selected.append(images[0])
        if len(selected) >= limit:
            break
    return selected[:limit]


def first_model_with_min_images(*, min_count: int = 2) -> tuple[str, list[Path]] | None:
    """Return the first model id and its images when at least ``min_count`` exist."""
    if min_count <= 0:
        return None
    for model_id in iter_model_ids():
        images = image_paths_for_model(model_id)
        if len(images) >= min_count:
            return model_id, images
    return None


def first_identity_with_min_images(*, min_count: int = 2) -> tuple[str, list[Path]] | None:
    """Alias for :func:`first_model_with_min_images`."""
    return first_model_with_min_images(min_count=min_count)


def first_two_distinct_models(*, min_images_each: int = 1) -> tuple[tuple[str, Path], tuple[str, Path]] | None:
    """Return two (model_id, image_path) pairs from different models."""
    if min_images_each <= 0:
        return None
    found: list[tuple[str, Path]] = []
    for model_id in iter_model_ids():
        images = image_paths_for_model(model_id)
        if len(images) >= min_images_each:
            found.append((model_id, images[0]))
        if len(found) >= 2:
            break
    if len(found) < 2:
        return None
    return found[0], found[1]


def first_two_distinct_identities(*, min_images_each: int = 1) -> tuple[tuple[str, Path], tuple[str, Path]] | None:
    """Alias for :func:`first_two_distinct_models`."""
    return first_two_distinct_models(min_images_each=min_images_each)


def load_rgb_image(path: Path) -> np.ndarray:
    """Load an image file as RGB uint8 numpy array."""
    import cv2

    image_bgr = cv2.imread(str(path))
    if image_bgr is None:
        raise RuntimeError(f"Failed to read image: {path}")
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
