"""Audit ORM models — verify_requests and register_requests."""

from sqlalchemy import Uuid

from app.db.models import RegisterRequest, VerifyRequest


def test_verify_request_table_name() -> None:
    assert VerifyRequest.__tablename__ == "verify_requests"


def test_verify_request_columns() -> None:
    expected = {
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
    assert expected == set(VerifyRequest.__mapper__.columns.keys())


def test_verify_request_id_unique_constraint() -> None:
    names = {c.name for c in VerifyRequest.__table__.constraints if hasattr(c, "name") and c.name}
    assert "uq_verify_requests_request_id" in names


def test_register_request_table_name() -> None:
    assert RegisterRequest.__tablename__ == "register_requests"


def test_register_request_columns() -> None:
    expected = {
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
    assert expected == set(RegisterRequest.__mapper__.columns.keys())


def test_register_request_id_unique_constraint() -> None:
    names = {c.name for c in RegisterRequest.__table__.constraints if hasattr(c, "name") and c.name}
    assert "uq_register_requests_request_id" in names


def test_audit_request_id_is_uuid() -> None:
    assert isinstance(VerifyRequest.__mapper__.columns["request_id"].type, Uuid)
    assert isinstance(RegisterRequest.__mapper__.columns["request_id"].type, Uuid)
