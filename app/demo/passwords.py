"""bcrypt helpers for demo user passwords (PLAN 11.1)."""

from __future__ import annotations

import bcrypt


def hash_password(plain_password: str) -> str:
    """Return bcrypt hash string (never store plaintext)."""
    digest = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return digest.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Check plaintext against stored bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False
