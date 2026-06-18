"""Integration tests for DriverRepository and VerifyRequestRepository."""

from __future__ import annotations

import uuid

import numpy as np
import pytest
from sqlalchemy import delete, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Driver, VerifyRequest
from app.db.repository import DriverRepository, VerifyRequestRepository
from app.db.session import get_engine, get_session_factory

pytestmark = [pytest.mark.integration, pytest.mark.db]

TEST_DRIVER_ID = "TEST_REPO_D001"
TEST_REQUEST_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _tables_exist() -> bool:
    inspector = inspect(get_engine())
    return inspector.has_table("drivers") and inspector.has_table("verify_requests")


@pytest.fixture(scope="module")
def require_tables() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — run alembic upgrade head")
    if not _tables_exist():
        pytest.skip("drivers/verify_requests missing — run alembic upgrade head")


@pytest.fixture
def db_session(require_tables: None) -> Session:
    session = get_session_factory()()
    session.execute(delete(VerifyRequest).where(VerifyRequest.request_id == TEST_REQUEST_ID))
    session.execute(delete(Driver).where(Driver.driver_id == TEST_DRIVER_ID))
    session.commit()
    try:
        yield session
    finally:
        session.execute(delete(VerifyRequest).where(VerifyRequest.request_id == TEST_REQUEST_ID))
        session.execute(delete(Driver).where(Driver.driver_id == TEST_DRIVER_ID))
        session.commit()
        session.close()


def _normalized_embedding(seed: int = 99) -> list[float]:
    vector = np.random.default_rng(seed).random(512).astype(np.float32)
    return (vector / np.linalg.norm(vector)).tolist()


def test_driver_repository_create_and_load(db_session: Session) -> None:
    embedding = _normalized_embedding()
    repo = DriverRepository(db_session)

    repo.create(
        driver_id=TEST_DRIVER_ID,
        full_name="Repo Test",
        reference_image_path=f"{TEST_DRIVER_ID}/reference.jpg",
        reference_embedding=embedding,
    )
    db_session.commit()

    assert repo.exists(TEST_DRIVER_ID) is True
    loaded = repo.get_by_driver_id(TEST_DRIVER_ID)
    assert loaded is not None
    assert loaded.full_name == "Repo Test"
    assert repo.get_reference_embedding(TEST_DRIVER_ID) == embedding


def test_verify_request_repository_create_and_get(db_session: Session) -> None:
    repo = VerifyRequestRepository(db_session)

    repo.create(
        request_id=TEST_REQUEST_ID,
        driver_id=TEST_DRIVER_ID,
        final_result="verified",
        live_score=0.93,
        similarity_score=0.71,
        processing_time_ms=55,
    )
    db_session.commit()

    row = repo.get_by_request_id(TEST_REQUEST_ID)
    assert row is not None
    assert row.final_result == "verified"
    assert row.processing_time_ms == 55
