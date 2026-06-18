"""Per-request context for distributed tracing (PLAN 10.1)."""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def set_request_id(request_id: str) -> Token[str | None]:
    """Bind ``request_id`` to the current async/task context."""
    return _request_id.set(request_id)


def get_request_id() -> str | None:
    """Return the active request id, if any."""
    return _request_id.get()


def get_request_uuid() -> uuid.UUID:
    """Return active request id as UUID, generating one when missing."""
    current = get_request_id()
    if current is None:
        current = str(uuid.uuid4())
        set_request_id(current)
    return uuid.UUID(current)


def reset_request_context(token: Token[str | None]) -> None:
    """Restore context after request handling."""
    _request_id.reset(token)
