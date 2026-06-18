"""Config path resolution for repo-relative model layout."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.paths import (
    REPO_ROOT,
    ensure_insightface_sdk_symlink,
    insightface_sdk_pack_path,
    resolve_repo_path,
)


def test_resolve_repo_path_relative() -> None:
    resolved = resolve_repo_path("models/insightface/buffalo_l")
    assert resolved == str((REPO_ROOT / "models/insightface/buffalo_l").resolve())


def test_settings_anti_spoof_threshold_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.anti_spoof_threshold == 0.3


def test_settings_face_match_threshold_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.face_match_threshold == 0.25


def test_settings_log_level_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.log_level == "INFO"


def test_settings_demo_ui_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEMO_UI_ENABLED", raising=False)
    settings = Settings(_env_file=None)
    assert settings.demo_ui_enabled is False


def test_settings_insightface_default_is_repo_relative() -> None:
    settings = Settings(_env_file=None)
    assert settings.insightface_buffalo_l_path == str(
        (REPO_ROOT / "models/insightface/buffalo_l").resolve()
    )


def test_settings_insightface_absolute_unchanged() -> None:
    settings = Settings(
        _env_file=None,
        **{"INSIGHTFACE_BUFFALO_L_PATH": "/app/models/insightface/buffalo_l"},
    )
    assert settings.insightface_buffalo_l_path == "/app/models/insightface/buffalo_l"


def test_insightface_sdk_pack_path(tmp_path: Path) -> None:
    pack_dir = tmp_path / "insightface" / "buffalo_l"
    pack_dir.mkdir(parents=True)
    assert insightface_sdk_pack_path(pack_dir) == (
        tmp_path / "insightface" / "models" / "buffalo_l"
    )


def test_ensure_insightface_sdk_symlink(tmp_path: Path) -> None:
    pack_dir = tmp_path / "insightface" / "buffalo_l"
    pack_dir.mkdir(parents=True)
    (pack_dir / "det_10g.onnx").write_bytes(b"x")

    ensure_insightface_sdk_symlink(pack_dir)

    link = tmp_path / "insightface" / "models" / "buffalo_l"
    assert link.is_symlink()
    assert link.resolve() == pack_dir.resolve()
    ensure_insightface_sdk_symlink(pack_dir)
    assert link.is_symlink()
