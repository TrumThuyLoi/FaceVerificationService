"""BFF — proxy face API for demo browser (PLAN 11.2 / 11.3)."""

from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from app.api.deps import get_driver_repository
from app.core.config import Settings, get_settings
from app.demo.deps import get_demo_jwt_claims
from app.demo.jwt_tokens import DemoTokenClaims
from app.demo.rbac import (
    assert_user_may_register,
    assert_user_may_verify,
    resolve_register_driver_id,
    resolve_verify_driver_id,
)
from app.db.repository import DriverRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["demo-bff"])


async def _forward_multipart(
    request: Request,
    *,
    path: str,
    settings: Settings,
    form_data: dict[str, str],
    upload: UploadFile,
) -> JSONResponse:
    if not settings.api_key:
        raise HTTPException(status_code=503, detail="API_KEY is not configured")

    image_bytes = await upload.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Image file is empty")

    content_type = upload.content_type or "image/jpeg"
    filename = upload.filename or "photo.jpg"

    transport = httpx.ASGITransport(app=request.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo-bff") as client:
        response = await client.post(
            path,
            data=form_data,
            files={"image": (filename, image_bytes, content_type)},
            headers={"X-API-Key": settings.api_key},
        )

    try:
        payload = response.json()
    except ValueError as exc:
        logger.exception("BFF non-JSON response from %s", path)
        raise HTTPException(status_code=502, detail="Face API returned invalid JSON") from exc

    return JSONResponse(
        content=payload,
        status_code=response.status_code,
        headers={
            "X-BFF-Upstream-Method": "POST",
            "X-BFF-Upstream-Path": path,
        },
    )


@router.get("/me")
def bff_demo_me(claims: DemoTokenClaims = Depends(get_demo_jwt_claims)) -> dict[str, str]:
    """Return JWT claims for the current demo user (PLAN 12.2; extended in 12.5)."""
    return {"sub": claims.sub, "username": claims.username, "role": claims.role}


@router.post("/register")
async def bff_register_driver(
    request: Request,
    full_name: str = Form(...),
    image: UploadFile = File(...),
    driver_id: str | None = Form(None),
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    settings: Settings = Depends(get_settings),
    driver_repository: DriverRepository = Depends(get_driver_repository),
) -> JSONResponse:
    """Forward driver enrollment to POST /drivers/register (X-API-Key server-side)."""
    resolved_driver_id = resolve_register_driver_id(
        claims=claims,
        client_driver_id=driver_id,
    )
    assert_user_may_register(
        claims=claims,
        driver_id=resolved_driver_id,
        driver_repository=driver_repository,
    )
    return await _forward_multipart(
        request,
        path="/drivers/register",
        settings=settings,
        form_data={
            "driver_id": resolved_driver_id,
            "full_name": full_name.strip(),
        },
        upload=image,
    )


@router.post("/verify")
async def bff_verify_driver(
    request: Request,
    image: UploadFile = File(...),
    driver_id: str | None = Form(None),
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    settings: Settings = Depends(get_settings),
    driver_repository: DriverRepository = Depends(get_driver_repository),
) -> JSONResponse:
    """Forward face verify to POST /verify (X-API-Key server-side)."""
    resolved_driver_id = resolve_verify_driver_id(
        claims=claims,
        client_driver_id=driver_id,
    )
    assert_user_may_verify(
        claims=claims,
        driver_id=resolved_driver_id,
        driver_repository=driver_repository,
    )
    return await _forward_multipart(
        request,
        path="/verify",
        settings=settings,
        form_data={"driver_id": resolved_driver_id},
        upload=image,
    )
