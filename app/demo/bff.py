"""BFF — proxy face API for demo browser (PLAN 11.2 / 11.3)."""

from __future__ import annotations

import logging
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import get_driver_repository
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.demo.deps import get_demo_jwt_claims, get_demo_user_repository
from app.demo.jwt_tokens import DemoTokenClaims
from app.demo.rbac import (
    assert_demo_admin,
    assert_user_may_register,
    assert_user_may_verify,
    resolve_register_driver_id,
    resolve_verify_driver_id,
)
from app.demo.admin_actions import delete_demo_driver, delete_demo_user
from app.demo.read import (
    build_admin_driver_detail,
    build_admin_driver_list,
    build_admin_user_list,
    build_me_profile,
    build_verify_history,
)
from app.demo.repository import DemoUserRepository
from app.demo.roles import DEMO_ROLE_ADMIN
from app.demo.signup import execute_demo_signup
from app.db.repository import DriverRepository, RegisterRequestRepository, VerifyRequestRepository
from app.services.image_storage_service import ImageStorageService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["demo-bff"])


def _verify_request_repository(db: Session = Depends(get_db)) -> VerifyRequestRepository:
    return VerifyRequestRepository(db)


def _register_request_repository(db: Session = Depends(get_db)) -> RegisterRequestRepository:
    return RegisterRequestRepository(db)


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


@router.get("/config")
def bff_demo_config(settings: Settings = Depends(get_settings)) -> dict[str, float | list[float]]:
    """Pipeline thresholds for demo UI score legend (PLAN 12.6)."""
    return {
        "anti_spoof_threshold": settings.anti_spoof_threshold,
        "face_match_threshold": settings.face_match_threshold,
        "live_score_min": 0.0,
        "live_score_max": 1.0,
        "similarity_score_min": -1.0,
        "similarity_score_max": 1.0,
    }


@router.get("/me")
def bff_demo_me(
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    driver_repository: DriverRepository = Depends(get_driver_repository),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """JWT claims + enrollment profile (PLAN 12.5)."""
    return build_me_profile(
        claims=claims,
        driver_repository=driver_repository,
        settings=settings,
    )


@router.get("/me/verify-history")
def bff_demo_me_verify_history(
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    verify_repository: VerifyRequestRepository = Depends(_verify_request_repository),
    settings: Settings = Depends(get_settings),
    limit: int = 50,
) -> dict[str, object]:
    """Verify audit rows for the current user (driver_id = username)."""
    return build_verify_history(
        driver_id=claims.username,
        verify_repository=verify_repository,
        settings=settings,
        limit=limit,
    )


@router.get("/images/driver-reference")
def bff_driver_reference_image(
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    driver_repository: DriverRepository = Depends(get_driver_repository),
    settings: Settings = Depends(get_settings),
    driver_id: str | None = None,
) -> Response:
    """Stream driver reference image (JWT — same origin for dashboard <img> via fetch)."""
    target_id = driver_id.strip() if driver_id else claims.username
    if claims.role != DEMO_ROLE_ADMIN and target_id != claims.username:
        raise HTTPException(status_code=403, detail="Forbidden")

    driver = driver_repository.get_by_driver_id(target_id)
    if driver is None or not driver.reference_image_path:
        raise HTTPException(status_code=404, detail="Reference image not found")

    storage = ImageStorageService(settings)
    fetched = storage.fetch_object_bytes(
        bucket=storage.bucket_for_driver_reference(),
        object_key=driver.reference_image_path,
    )
    if fetched is None:
        raise HTTPException(status_code=404, detail="Reference image unavailable")

    body, content_type = fetched
    return Response(content=body, media_type=content_type)


@router.get("/images/verify-input/{request_id}")
def bff_verify_input_image(
    request_id: UUID,
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    verify_repository: VerifyRequestRepository = Depends(_verify_request_repository),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Stream verify audit input image for history thumbnails."""
    row = verify_repository.get_by_request_id(request_id)
    if row is None or not row.input_image_path:
        raise HTTPException(status_code=404, detail="Verify image not found")
    if claims.role != DEMO_ROLE_ADMIN and row.driver_id != claims.username:
        raise HTTPException(status_code=403, detail="Forbidden")

    storage = ImageStorageService(settings)
    fetched = storage.fetch_object_bytes(
        bucket=storage.bucket_for_verify_audit(),
        object_key=row.input_image_path,
    )
    if fetched is None:
        raise HTTPException(status_code=404, detail="Verify image unavailable")

    body, content_type = fetched
    return Response(content=body, media_type=content_type)


@router.get("/admin/drivers")
def bff_admin_list_drivers(
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    driver_repository: DriverRepository = Depends(get_driver_repository),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """List all enrolled drivers (admin only)."""
    assert_demo_admin(claims)
    return build_admin_driver_list(
        driver_repository=driver_repository,
        settings=settings,
    )


@router.get("/admin/drivers/{driver_id}")
def bff_admin_driver_detail(
    driver_id: str,
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    driver_repository: DriverRepository = Depends(get_driver_repository),
    verify_repository: VerifyRequestRepository = Depends(_verify_request_repository),
    settings: Settings = Depends(get_settings),
    limit: int = 50,
) -> dict[str, object]:
    """Driver profile + verify history (admin only)."""
    assert_demo_admin(claims)
    detail = build_admin_driver_detail(
        driver_id=driver_id.strip(),
        driver_repository=driver_repository,
        verify_repository=verify_repository,
        settings=settings,
        history_limit=limit,
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Driver not found")
    return detail


@router.get("/admin/users")
def bff_admin_list_users(
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    demo_repo: DemoUserRepository = Depends(get_demo_user_repository),
    driver_repository: DriverRepository = Depends(get_driver_repository),
) -> dict[str, object]:
    """List demo web accounts (admin only)."""
    assert_demo_admin(claims)
    return build_admin_user_list(
        demo_repo=demo_repo,
        driver_repository=driver_repository,
    )


@router.delete("/admin/users/{username}")
def bff_admin_delete_user(
    username: str,
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    demo_repo: DemoUserRepository = Depends(get_demo_user_repository),
    driver_repository: DriverRepository = Depends(get_driver_repository),
    verify_repository: VerifyRequestRepository = Depends(_verify_request_repository),
    register_repository: RegisterRequestRepository = Depends(_register_request_repository),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Delete demo user and linked driver enrollment (admin only)."""
    assert_demo_admin(claims)
    return delete_demo_user(
        username=username,
        demo_repo=demo_repo,
        driver_repository=driver_repository,
        verify_repository=verify_repository,
        register_repository=register_repository,
        settings=settings,
        db=db,
    )


@router.delete("/admin/drivers/{driver_id}")
def bff_admin_delete_driver(
    driver_id: str,
    claims: DemoTokenClaims = Depends(get_demo_jwt_claims),
    driver_repository: DriverRepository = Depends(get_driver_repository),
    verify_repository: VerifyRequestRepository = Depends(_verify_request_repository),
    register_repository: RegisterRequestRepository = Depends(_register_request_repository),
    demo_repo: DemoUserRepository = Depends(get_demo_user_repository),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Delete driver enrollment, audit rows, and linked demo user (admin only)."""
    assert_demo_admin(claims)
    return delete_demo_driver(
        driver_id=driver_id,
        driver_repository=driver_repository,
        verify_repository=verify_repository,
        register_repository=register_repository,
        demo_repo=demo_repo,
        settings=settings,
        db=db,
    )


@router.post("/signup")
async def bff_demo_signup(
    request: Request,
    background_tasks: BackgroundTasks,
    username: str = Form(...),
    password: str = Form(...),
    full_name: str = Form(...),
    image: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
    demo_repo: DemoUserRepository = Depends(get_demo_user_repository),
    driver_repository: DriverRepository = Depends(get_driver_repository),
) -> JSONResponse:
    """Unified signup: demo_users + face enroll (PLAN 12.4b)."""
    return await execute_demo_signup(
        request=request,
        background_tasks=background_tasks,
        username=username,
        password=password,
        full_name=full_name,
        image=image,
        settings=settings,
        db=db,
        demo_repo=demo_repo,
        driver_repository=driver_repository,
    )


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
