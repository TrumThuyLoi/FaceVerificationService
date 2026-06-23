"""Shared validation for demo auth and signup forms."""

from __future__ import annotations

import re

_MIN_PASSWORD_LEN = 8
_USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]{3,64}$")


def normalize_username(raw: str) -> str:
    """Strip whitespace; preserve user-chosen casing (e.g. D0001)."""
    return raw.strip()


def validate_username(username: str) -> str | None:
    if not _USERNAME_PATTERN.fullmatch(username):
        return "Username: 3–64 ký tự, chỉ chữ, số và _"
    return None


def validate_password(password: str) -> str | None:
    if len(password) < _MIN_PASSWORD_LEN:
        return f"Password tối thiểu {_MIN_PASSWORD_LEN} ký tự"
    return None


def validate_full_name(full_name: str) -> str | None:
    normalized = full_name.strip()
    if not normalized:
        return "Họ tên không được để trống"
    if len(normalized) > 128:
        return "Họ tên tối đa 128 ký tự"
    return None
