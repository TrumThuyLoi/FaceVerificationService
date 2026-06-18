"""FastAPI application entrypoint."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import get_settings
from app.core.device import resolve_device
from app.core.anti_spoof_loader import (
    load_anti_spoof_model,
    shutdown_anti_spoof_model,
    warmup_anti_spoof_model,
)
from app.core.insightface_embedder_loader import (
    load_insightface_embedder,
    shutdown_insightface_embedder,
    warmup_insightface_embedder,
)
from app.core.insightface_loader import (
    load_insightface_detect,
    shutdown_insightface,
    warmup_insightface_detect,
)
from app.core.logging import setup_logging
from app.middleware.request_id import RequestContextMiddleware
from app.utils.response import build_api_response

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: logging, settings, device label, AI model load + warmup."""
    setup_logging()
    settings = get_settings()
    device = resolve_device()
    logger.info("Inference device: %s", device)

    insightface_app = load_insightface_detect(settings)
    if insightface_app is not None:
        warmup_insightface_detect(insightface_app)

    anti_spoof_model = load_anti_spoof_model(settings)
    if anti_spoof_model is not None:
        warmup_anti_spoof_model(anti_spoof_model)

    insightface_embedder = load_insightface_embedder(settings)
    if insightface_embedder is not None:
        warmup_insightface_embedder(insightface_embedder)

    app.state.insightface_app = insightface_app
    app.state.anti_spoof_model = anti_spoof_model
    app.state.insightface_embedder = insightface_embedder
    app.state.inference_device = device
    yield
    shutdown_anti_spoof_model()
    shutdown_insightface_embedder()
    shutdown_insightface()


def create_app() -> FastAPI:
    """Application factory used by uvicorn and tests."""
    application = FastAPI(
        title="Face Verification Service",
        lifespan=lifespan,
    )
    application.add_middleware(RequestContextMiddleware)
    application.include_router(api_router)

    if get_settings().demo_ui_enabled:
        from app.demo.pages import WEB_DEMO_DIR
        from app.demo.router import router as demo_router

        application.mount(
            "/demo/static",
            StaticFiles(directory=WEB_DEMO_DIR),
            name="demo-static",
        )
        application.include_router(demo_router)
        logger.info("Demo Web UI enabled at /demo/*")

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        """Map HTTP errors to unified API envelope (docs/API.md)."""
        if exc.status_code == 401:
            body = build_api_response(
                success=False,
                data={},
                error={"code": "UNAUTHORIZED", "message": "Unauthorized"},
            )
            return JSONResponse(status_code=401, content=body)
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    return application


app = create_app()
