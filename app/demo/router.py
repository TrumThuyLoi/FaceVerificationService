"""Demo Web UI routes — static pages, auth, BFF (PLAN 11.1–11.3, 12.2)."""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import DemoUser
from app.db.session import get_db
from app.demo.bff import router as bff_router
from app.demo.jwt_tokens import create_access_token
from app.demo.pages import demo_home_page, login_page, register_page
from app.demo.passwords import hash_password, verify_password
from app.demo.repository import DemoUserRepository, DuplicateDemoUsernameError
from app.demo.roles import DEMO_ADMIN_USERNAME

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/demo", tags=["demo"])
router.include_router(bff_router)

_USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]{3,64}$")
_MIN_PASSWORD_LEN = 8


def _normalize_username(raw: str) -> str:
    return raw.strip().lower()


def _validate_username(username: str) -> str | None:
    if not _USERNAME_PATTERN.fullmatch(username):
        return "Username: 3–64 ký tự, chỉ chữ, số và _"
    return None


def _validate_password(password: str) -> str | None:
    if len(password) < _MIN_PASSWORD_LEN:
        return f"Password tối thiểu {_MIN_PASSWORD_LEN} ký tự"
    return None


def _wants_json_response(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    return "application/json" in accept


def _login_json_response(*, user: DemoUser, settings: Settings) -> JSONResponse:
    token = create_access_token(user=user, settings=settings)
    return JSONResponse(
        content={"access_token": token, "token_type": "bearer"},
        status_code=200,
    )


def _login_error_response(
    *,
    request: Request,
    username: str,
    message: str = "Sai username hoặc password",
) -> HTMLResponse | JSONResponse:
    if _wants_json_response(request):
        return JSONResponse(status_code=401, content={"detail": message})
    return HTMLResponse(
        login_page(error=message, username=username),
        status_code=401,
    )


def _demo_user_repo(db: Session = Depends(get_db)) -> DemoUserRepository:
    return DemoUserRepository(db)


@router.get("", response_class=HTMLResponse)
def demo_home() -> HTMLResponse:
    """Face demo page — HTML public; JS enforces JWT client-side (PLAN 12.4)."""
    return HTMLResponse(demo_home_page())


@router.get("/register", response_class=HTMLResponse)
def register_form() -> HTMLResponse:
    return HTMLResponse(register_page())


@router.post("/register", response_class=HTMLResponse, response_model=None)
def register_submit(
    username: str = Form(...),
    password: str = Form(...),
    repo: DemoUserRepository = Depends(_demo_user_repo),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    normalized = _normalize_username(username)
    if normalized == DEMO_ADMIN_USERNAME:
        return HTMLResponse(
            register_page(error="Username không được sử dụng", username=username),
            status_code=400,
        )
    if err := _validate_username(normalized):
        return HTMLResponse(register_page(error=err, username=username), status_code=400)
    if err := _validate_password(password):
        return HTMLResponse(register_page(error=err, username=normalized), status_code=400)
    if repo.username_exists(normalized):
        return HTMLResponse(
            register_page(error="Username đã tồn tại", username=normalized),
            status_code=409,
        )

    password_hash = hash_password(password)
    try:
        repo.create(username=normalized, password_hash=password_hash)
        db.commit()
    except DuplicateDemoUsernameError:
        db.rollback()
        return HTMLResponse(
            register_page(error="Username đã tồn tại", username=normalized),
            status_code=409,
        )

    logger.info("Demo user registered username=%s", normalized)
    return RedirectResponse(url="/demo/login", status_code=303)


@router.get("/login", response_class=HTMLResponse)
def login_form() -> HTMLResponse:
    return HTMLResponse(login_page())


@router.post("/login", response_model=None)
async def login_submit(
    request: Request,
    repo: DemoUserRepository = Depends(_demo_user_repo),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse | JSONResponse | RedirectResponse:
    content_type = request.headers.get("content-type", "")
    credentials: dict[str, Any]
    if content_type.startswith("application/json"):
        credentials = await request.json()
        username_raw = str(credentials.get("username", ""))
        password = str(credentials.get("password", ""))
        wants_json = True
    else:
        form = await request.form()
        username_raw = str(form.get("username", ""))
        password = str(form.get("password", ""))
        wants_json = _wants_json_response(request)

    normalized = _normalize_username(username_raw)
    user = repo.get_by_username(normalized)
    if user is None or not verify_password(password, user.password_hash):
        if wants_json:
            return JSONResponse(status_code=401, content={"detail": "Sai username hoặc password"})
        return _login_error_response(request=request, username=normalized)

    logger.info("Demo user login username=%s", normalized)
    if wants_json:
        return _login_json_response(user=user, settings=settings)
    return RedirectResponse(url="/demo", status_code=303)
