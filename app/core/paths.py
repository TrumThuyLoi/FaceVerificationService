"""Repository root — resolve relative paths for local self-contained layout."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def resolve_repo_path(value: str) -> str:
    """Expand user home; resolve repo-relative paths to absolute."""
    path = Path(value).expanduser()
    if path.is_absolute():
        return str(path)
    return str((REPO_ROOT / path).resolve())


def insightface_sdk_pack_path(pack_dir: Path) -> Path:
    """Path InsightFace SDK resolves via {root}/models/{name}/."""
    resolved = pack_dir.resolve()
    return resolved.parent / "models" / resolved.name


def ensure_insightface_sdk_symlink(pack_dir: Path) -> None:
    """Link SDK nested path to flat pack dir (InsightFace uses root/models/name/)."""
    pack_dir = pack_dir.resolve()
    link_path = insightface_sdk_pack_path(pack_dir)
    if link_path.is_symlink() and link_path.resolve() == pack_dir:
        return
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.is_symlink() or link_path.is_file():
        link_path.unlink()
    elif link_path.is_dir():
        return
    link_path.symlink_to(f"../{pack_dir.name}", target_is_directory=True)
