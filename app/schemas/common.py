"""Shared API schema types."""

from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Standard error object in API responses."""

    code: str
    message: str


class ApiResponse(BaseModel):
    """Envelope returned by every endpoint."""

    success: bool
    request_id: str
    data: dict[str, Any] = Field(default_factory=dict)
    error: ErrorDetail | None = None
