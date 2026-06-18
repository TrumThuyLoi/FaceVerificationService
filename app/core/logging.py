"""Application logging configuration (PLAN 10.1 — structured JSON)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.core.request_context import get_request_id

_STANDARD_LOG_ATTRS = {
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "module",
    "msecs",
    "message",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "taskName",
    "thread",
    "threadName",
}


class StructuredJsonFormatter(logging.Formatter):
    """Emit one JSON object per log line for grep/aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = get_request_id()
        if request_id:
            payload["request_id"] = request_id
        for key, value in record.__dict__.items():
            if key in _STANDARD_LOG_ATTRS or key.startswith("_"):
                continue
            payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def resolve_log_level(name: str) -> int:
    """Map ``LOG_LEVEL`` env string to ``logging`` constant."""
    normalized = name.strip().upper()
    level = logging.getLevelNamesMapping().get(normalized)
    if level is None:
        raise ValueError(f"Invalid LOG_LEVEL: {name!r}")
    return level


def setup_logging(level: int | None = None) -> None:
    """Configure root logger for the service process."""
    if level is None:
        from app.core.config import get_settings

        level = resolve_log_level(get_settings().log_level)

    handler = logging.StreamHandler()
    handler.setFormatter(StructuredJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
