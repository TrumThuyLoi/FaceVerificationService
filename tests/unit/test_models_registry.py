"""SQLAlchemy model registry — all ORM tables registered on Base.metadata."""

from app.db.base import Base
from app.db.models import ORM_MODELS, DemoUser, Driver, RegisterRequest, VerifyRequest


def test_orm_models_registry() -> None:
    assert ORM_MODELS == (Driver, VerifyRequest, RegisterRequest, DemoUser)


def test_base_metadata_includes_all_tables() -> None:
    assert set(Base.metadata.tables.keys()) == {
        "drivers",
        "verify_requests",
        "register_requests",
        "demo_users",
    }


def test_each_model_maps_to_expected_table() -> None:
    assert Driver.__tablename__ == "drivers"
    assert VerifyRequest.__tablename__ == "verify_requests"
    assert RegisterRequest.__tablename__ == "register_requests"
    assert DemoUser.__tablename__ == "demo_users"
