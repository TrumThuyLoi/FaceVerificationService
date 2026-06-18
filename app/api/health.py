"""GET /health — liveness probe (no API key)."""

from fastapi import APIRouter

from app.core.device import resolve_device
from app.schemas.common import ApiResponse
from app.utils.response import build_api_response

router = APIRouter(tags=["health"])


@router.get("/health", response_model=ApiResponse)
def health() -> dict:
    """Return service status and inference device label."""
    return build_api_response(
        success=True,
        data={"status": "ok", "device": resolve_device()},
        error=None,
    )
