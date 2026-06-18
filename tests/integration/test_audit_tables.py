"""Integration tests for verify_requests and register_requests audit tables."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import RegisterRequest, VerifyRequest
from app.db.session import get_engine, get_session_factory

pytestmark = [pytest.mark.integration, pytest.mark.db]

TEST_VERIFY_REQUEST_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
TEST_REGISTER_REQUEST_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
TEST_DRIVER_ID = "TEST_AUDIT_D001"


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _audit_tables_exist() -> bool:
    inspector = inspect(get_engine())
    return inspector.has_table("verify_requests") and inspector.has_table("register_requests")


@pytest.fixture(scope="module")
def require_audit_tables() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — set POSTGRES_* and run alembic upgrade head")
    if not _audit_tables_exist():
        pytest.skip("audit tables missing — run: alembic upgrade head")


@pytest.fixture
def db_session(require_audit_tables: None) -> Session:
    session = get_session_factory()()
    session.execute(delete(VerifyRequest).where(VerifyRequest.request_id == TEST_VERIFY_REQUEST_ID))
    session.execute(delete(RegisterRequest).where(RegisterRequest.request_id == TEST_REGISTER_REQUEST_ID))
    session.commit()
    try:
        yield session
    finally:
        session.execute(delete(VerifyRequest).where(VerifyRequest.request_id == TEST_VERIFY_REQUEST_ID))
        session.execute(delete(RegisterRequest).where(RegisterRequest.request_id == TEST_REGISTER_REQUEST_ID))
        session.commit()
        session.close()


def test_verify_requests_table_columns(require_audit_tables: None) -> None:
    columns = {col["name"] for col in inspect(get_engine()).get_columns("verify_requests")}
    assert columns == {
        "id",
        "request_id",
        "driver_id",
        "input_image_path",
        "live_score",
        "similarity_score",
        "final_result",
        "error_code",
        "processing_time_ms",
        "created_at",
    }


def test_register_requests_table_columns(require_audit_tables: None) -> None:
    columns = {col["name"] for col in inspect(get_engine()).get_columns("register_requests")}
    assert columns == {
        "id",
        "request_id",
        "driver_id",
        "full_name",
        "input_image_path",
        "final_result",
        "error_code",
        "processing_time_ms",
        "created_at",
    }


def test_verify_request_insert_success_audit(db_session: Session) -> None:
    row = VerifyRequest(
        request_id=TEST_VERIFY_REQUEST_ID,
        driver_id=TEST_DRIVER_ID,
        input_image_path="2026/06/11/test.jpg",
        live_score=0.93,
        similarity_score=0.71,
        final_result="verified",
        error_code=None,
        processing_time_ms=42,
    )
    db_session.add(row)
    db_session.commit()

    loaded = db_session.scalar(
        select(VerifyRequest).where(VerifyRequest.request_id == TEST_VERIFY_REQUEST_ID)
    )
    assert loaded is not None
    assert loaded.final_result == "verified"
    assert loaded.processing_time_ms == 42


def test_verify_request_insert_failure_audit(db_session: Session) -> None:
    row = VerifyRequest(
        request_id=TEST_VERIFY_REQUEST_ID,
        driver_id=TEST_DRIVER_ID,
        input_image_path=None,
        final_result=None,
        error_code="DRIVER_NOT_FOUND",
        processing_time_ms=0,
    )
    db_session.add(row)
    db_session.commit()

    loaded = db_session.scalar(
        select(VerifyRequest).where(VerifyRequest.request_id == TEST_VERIFY_REQUEST_ID)
    )
    assert loaded is not None
    assert loaded.error_code == "DRIVER_NOT_FOUND"
    assert loaded.input_image_path is None


def test_verify_request_id_unique(db_session: Session) -> None:
    db_session.add(
        VerifyRequest(
            request_id=TEST_VERIFY_REQUEST_ID,
            driver_id=TEST_DRIVER_ID,
            error_code="DRIVER_NOT_FOUND",
            processing_time_ms=0,
        )
    )
    db_session.commit()

    db_session.add(
        VerifyRequest(
            request_id=TEST_VERIFY_REQUEST_ID,
            driver_id="OTHER",
            error_code="INVALID_IMAGE",
            processing_time_ms=0,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_register_request_insert(db_session: Session) -> None:
    row = RegisterRequest(
        request_id=TEST_REGISTER_REQUEST_ID,
        driver_id=TEST_DRIVER_ID,
        full_name="Audit Test Driver",
        input_image_path="2026/06/11/register.jpg",
        final_result="registered",
        error_code=None,
        processing_time_ms=55,
    )
    db_session.add(row)
    db_session.commit()

    loaded = db_session.scalar(
        select(RegisterRequest).where(RegisterRequest.request_id == TEST_REGISTER_REQUEST_ID)
    )
    assert loaded is not None
    assert loaded.full_name == "Audit Test Driver"
    assert loaded.final_result == "registered"
