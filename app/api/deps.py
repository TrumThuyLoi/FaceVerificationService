"""FastAPI dependencies (auth, settings)."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.repository import DriverRepository
from app.db.session import get_db


def get_app_settings() -> Settings:
    """Inject cached application settings."""
    return get_settings()


def get_driver_repository(db: Session = Depends(get_db)) -> DriverRepository:
    """Inject DriverRepository for register/verify pre-checks."""
    return DriverRepository(db)


async def require_api_key(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Validate X-API-Key for protected POST endpoints."""
    if not settings.api_key or x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Unauthorized")
