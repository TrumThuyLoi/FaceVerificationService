"""Test helpers — purge/seed demo_users + drivers pair."""

from __future__ import annotations

from pathlib import Path

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.demo.defaults import DEMO_DEFAULT_DRIVER_PASSWORD
from app.demo.pair_sync import purge_demo_pair, seed_demo_pair_http


def purge_demo_pair_id(driver_id: str) -> None:
    """Best-effort idempotent purge; ignores DB unavailable."""
    get_settings.cache_clear()
    session = get_session_factory()()
    try:
        purge_demo_pair(session, driver_id, settings=get_settings())
    except SQLAlchemyError:
        session.rollback()
    finally:
        session.close()


def seed_demo_pair_id(
    client: httpx.Client,
    driver_id: str,
    image_bytes: bytes,
    *,
    password: str = DEMO_DEFAULT_DRIVER_PASSWORD,
    full_name: str | None = None,
) -> dict[str, object]:
    """Seed via live stack POST /demo/api/signup."""
    display_name = full_name or f"Demo Driver {driver_id}"
    response = client.post(
        "/demo/api/signup",
        data={
            "username": driver_id,
            "password": password,
            "full_name": display_name,
        },
        files={"image": ("reference.jpg", image_bytes, "image/jpeg")},
        headers={"Accept": "application/json"},
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"POST /demo/api/signup failed HTTP {response.status_code}: {response.text[:800]}"
        )
    body = response.json()
    if not body.get("access_token"):
        raise RuntimeError(f"Signup missing access_token: {body}")
    return body


def seed_demo_pair_from_file(
    *,
    base_url: str,
    driver_id: str,
    image_path: Path,
    password: str = DEMO_DEFAULT_DRIVER_PASSWORD,
    full_name: str | None = None,
) -> dict[str, object]:
    return seed_demo_pair_http(
        base_url=base_url,
        driver_id=driver_id,
        image_path=image_path,
        password=password,
        full_name=full_name,
    )
