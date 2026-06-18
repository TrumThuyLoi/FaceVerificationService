"""Unified API response envelope (AGENT.md API Standards)."""

import uuid
from typing import Any

from app.core.request_context import get_request_id


def build_api_response(
    *,
    success: bool,
    data: dict[str, Any] | None = None,
    error: dict[str, str] | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Build `{success, request_id, data, error}` response body."""
    resolved_request_id = request_id or get_request_id() or str(uuid.uuid4())
    return {
        "success": success,
        "request_id": resolved_request_id,
        "data": data if data is not None else {},
        "error": error,
    }


def verify_failure_data(
    *,
    driver_id: str | None = None,
    live_score: float | None = None,
) -> dict[str, Any]:
    """Standard `/verify` data payload when success is false."""
    return {
        "driver_id": driver_id,
        "final_result": None,
        "live_score": live_score,
        "similarity_score": None,
    }


def register_failure_data(
    *,
    driver_id: str | None = None,
    full_name: str | None = None,
) -> dict[str, Any]:
    """Standard `/drivers/register` data payload when success is false."""
    return {
        "driver_id": driver_id,
        "full_name": full_name,
        "reference_image_path": None,
    }
