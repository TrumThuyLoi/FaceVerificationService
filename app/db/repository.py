"""Repository layer — database access for drivers and verify audit (docs/DATABASE.md)."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Driver, RegisterRequest, VerifyRequest


def _as_float_list(values: list[float] | object) -> list[float]:
    """Normalize pgvector/numpy embeddings to a plain Python list."""
    if hasattr(values, "tolist"):
        return list(values.tolist())
    return list(values)


class DriverRepository:
    """CRUD helpers for `drivers` — used before verify/register and to load reference embeddings."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def exists(self, driver_id: str) -> bool:
        """Return True when a driver row exists for the business driver_id."""
        return self.get_by_driver_id(driver_id) is not None

    def get_by_driver_id(self, driver_id: str) -> Driver | None:
        """Load driver by business driver_id or None."""
        return self._session.scalar(select(Driver).where(Driver.driver_id == driver_id))

    def get_reference_embedding(self, driver_id: str) -> list[float] | None:
        """Return normalized reference embedding for verify pipeline, or None if missing."""
        driver = self.get_by_driver_id(driver_id)
        if driver is None:
            return None
        return _as_float_list(driver.reference_embedding)

    def create(
        self,
        *,
        driver_id: str,
        full_name: str,
        reference_image_path: str,
        reference_embedding: list[float],
    ) -> Driver:
        """Insert a new driver row (caller commits the session)."""
        driver = Driver(
            driver_id=driver_id,
            full_name=full_name,
            reference_image_path=reference_image_path,
            reference_embedding=reference_embedding,
        )
        self._session.add(driver)
        self._session.flush()
        return driver

    def list_all(self, *, limit: int = 200) -> list[Driver]:
        """List drivers newest first (demo admin dashboard)."""
        stmt = select(Driver).order_by(Driver.created_at.desc()).limit(limit)
        return list(self._session.scalars(stmt))

    def delete_by_driver_id(self, driver_id: str) -> bool:
        """Delete driver row; caller commits."""
        driver = self.get_by_driver_id(driver_id)
        if driver is None:
            return False
        self._session.delete(driver)
        self._session.flush()
        return True


class VerifyRequestRepository:
    """Insert audit rows for POST /verify (async caller commits after insert)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        request_id: uuid.UUID,
        driver_id: str,
        input_image_path: str | None = None,
        live_score: float | None = None,
        similarity_score: float | None = None,
        final_result: str | None = None,
        error_code: str | None = None,
        processing_time_ms: int | None = None,
    ) -> VerifyRequest:
        """Insert verify audit row (caller commits the session)."""
        row = VerifyRequest(
            request_id=request_id,
            driver_id=driver_id,
            input_image_path=input_image_path,
            live_score=live_score,
            similarity_score=similarity_score,
            final_result=final_result,
            error_code=error_code,
            processing_time_ms=processing_time_ms,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def get_by_request_id(self, request_id: uuid.UUID) -> VerifyRequest | None:
        """Load audit row by API request_id."""
        return self._session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )

    def list_by_driver_id(self, driver_id: str, *, limit: int = 50) -> list[VerifyRequest]:
        """Verify audit rows for one driver, newest first."""
        stmt = (
            select(VerifyRequest)
            .where(VerifyRequest.driver_id == driver_id)
            .order_by(VerifyRequest.created_at.desc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt))

    def delete_by_driver_id(self, driver_id: str) -> int:
        """Delete verify audit rows for a driver; caller commits."""
        result = self._session.execute(
            delete(VerifyRequest).where(VerifyRequest.driver_id == driver_id)
        )
        self._session.flush()
        return int(result.rowcount or 0)


class RegisterRequestRepository:
    """Insert audit rows for POST /drivers/register (async caller commits after insert)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        request_id: uuid.UUID,
        driver_id: str,
        full_name: str,
        input_image_path: str | None = None,
        final_result: str | None = None,
        error_code: str | None = None,
        processing_time_ms: int | None = None,
    ) -> RegisterRequest:
        """Insert register audit row (caller commits the session)."""
        row = RegisterRequest(
            request_id=request_id,
            driver_id=driver_id,
            full_name=full_name,
            input_image_path=input_image_path,
            final_result=final_result,
            error_code=error_code,
            processing_time_ms=processing_time_ms,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def get_by_request_id(self, request_id: uuid.UUID) -> RegisterRequest | None:
        """Load audit row by API request_id."""
        return self._session.scalar(
            select(RegisterRequest).where(RegisterRequest.request_id == request_id)
        )

    def delete_by_driver_id(self, driver_id: str) -> int:
        """Delete register audit rows for a driver; caller commits."""
        result = self._session.execute(
            delete(RegisterRequest).where(RegisterRequest.driver_id == driver_id)
        )
        self._session.flush()
        return int(result.rowcount or 0)
