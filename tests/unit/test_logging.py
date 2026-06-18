"""Structured logging and request context (PLAN 10.1)."""

from __future__ import annotations

import json
import logging
import uuid

import pytest

from app.core.logging import StructuredJsonFormatter, resolve_log_level, setup_logging
from app.core.request_context import get_request_id, reset_request_context, set_request_id


def test_structured_log_includes_request_id_when_context_set() -> None:
    formatter = StructuredJsonFormatter()
    token = set_request_id("550e8400-e29b-41d4-a716-446655440000")
    try:
        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="verify completed",
            args=(),
            exc_info=None,
        )
        payload = json.loads(formatter.format(record))
    finally:
        reset_request_context(token)

    assert payload["level"] == "INFO"
    assert payload["message"] == "verify completed"
    assert payload["request_id"] == "550e8400-e29b-41d4-a716-446655440000"


def test_structured_log_omits_request_id_without_context() -> None:
    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="test.logger",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="startup",
        args=(),
        exc_info=None,
    )
    payload = json.loads(formatter.format(record))
    assert "request_id" not in payload


def test_resolve_log_level_accepts_common_names() -> None:
    assert resolve_log_level("info") == logging.INFO
    assert resolve_log_level("WARNING") == logging.WARNING


def test_resolve_log_level_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Invalid LOG_LEVEL"):
        resolve_log_level("verbose")


def test_setup_logging_uses_configured_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    from app.core.config import get_settings

    get_settings.cache_clear()
    setup_logging()
    assert logging.getLogger().level == logging.WARNING
    get_settings.cache_clear()
