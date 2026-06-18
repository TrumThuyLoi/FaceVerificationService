"""Integration tests for drivers table (requires migrated PostgreSQL + pgvector)."""

from __future__ import annotations

import numpy as np
import pytest
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Driver
from app.db.session import get_engine, get_session_factory

pytestmark = [pytest.mark.integration, pytest.mark.db]

TEST_DRIVER_ID = "TEST_DRIVER_PHASE2"


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _drivers_table_exists() -> bool:
    return inspect(get_engine()).has_table("drivers")


@pytest.fixture(scope="module")
def require_drivers_table() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — set POSTGRES_* and run alembic upgrade head")
    if not _drivers_table_exists():
        pytest.skip("drivers table missing — run: alembic upgrade head")


@pytest.fixture
def db_session(require_drivers_table: None) -> Session:
    session = get_session_factory()()
    session.execute(delete(Driver).where(Driver.driver_id == TEST_DRIVER_ID))
    session.commit()
    try:
        yield session
    finally:
        session.execute(delete(Driver).where(Driver.driver_id == TEST_DRIVER_ID))
        session.commit()
        session.close()


def _normalized_embedding(seed: int = 42) -> list[float]:
    vector = np.random.default_rng(seed).random(512).astype(np.float32)
    return (vector / np.linalg.norm(vector)).tolist()


def test_drivers_table_columns(require_drivers_table: None) -> None:
    columns = {col["name"] for col in inspect(get_engine()).get_columns("drivers")}
    assert columns == {
        "id",
        "driver_id",
        "full_name",
        "reference_image_path",
        "reference_embedding",
        "created_at",
        "updated_at",
    }


def test_drivers_insert_select_vector(db_session: Session) -> None:
    embedding = _normalized_embedding()
    driver = Driver(
        driver_id=TEST_DRIVER_ID,
        full_name="Phase 2 Test",
        reference_image_path=f"{TEST_DRIVER_ID}/reference.jpg",
        reference_embedding=embedding,
    )
    db_session.add(driver)
    db_session.commit()

    row = db_session.scalar(select(Driver).where(Driver.driver_id == TEST_DRIVER_ID))
    assert row is not None
    assert row.full_name == "Phase 2 Test"
    assert row.reference_image_path == f"{TEST_DRIVER_ID}/reference.jpg"
    assert len(row.reference_embedding) == 512
    assert abs(float(np.linalg.norm(np.array(row.reference_embedding, dtype=np.float32))) - 1.0) < 1e-5


def test_drivers_driver_id_unique(db_session: Session) -> None:
    embedding = _normalized_embedding(seed=7)
    db_session.add(
        Driver(
            driver_id=TEST_DRIVER_ID,
            full_name="First",
            reference_image_path=f"{TEST_DRIVER_ID}/reference.jpg",
            reference_embedding=embedding,
        )
    )
    db_session.commit()

    db_session.add(
        Driver(
            driver_id=TEST_DRIVER_ID,
            full_name="Duplicate",
            reference_image_path=f"{TEST_DRIVER_ID}/reference2.jpg",
            reference_embedding=embedding,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
