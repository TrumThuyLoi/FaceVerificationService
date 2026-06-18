"""Request-scoped tracing middleware (PLAN 10.1)."""

from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.request_context import reset_request_context, set_request_id

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


def _resolve_request_id(header_value: str | None) -> str:
    if not header_value:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(header_value))
    except ValueError:
        return str(uuid.uuid4())


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign ``request_id``, emit structured access log, echo id in response."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = _resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        token = set_request_id(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "HTTP %s %s status=%s duration_ms=%s",
                request.method,
                request.url.path,
                status_code,
                elapsed_ms,
            )
            reset_request_context(token)
