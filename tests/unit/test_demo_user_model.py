"""demo_users.role column (PLAN 12.1)."""

from sqlalchemy import BigInteger, String

from app.db.models import DemoUser


def test_demo_user_table_name() -> None:
    assert DemoUser.__tablename__ == "demo_users"


def test_demo_user_columns() -> None:
    columns = DemoUser.__mapper__.columns
    assert set(columns.keys()) == {"id", "username", "password_hash", "role", "created_at"}


def test_demo_user_role_column() -> None:
    col = DemoUser.__mapper__.columns["role"]
    assert isinstance(col.type, String)
    assert col.type.length == 16
    assert col.server_default is not None


def test_demo_user_username_unique() -> None:
    names = {c.name for c in DemoUser.__table__.constraints if getattr(c, "name", None)}
    assert "uq_demo_users_username" in names


def test_demo_user_primary_key_is_bigint() -> None:
    id_col = DemoUser.__mapper__.columns["id"]
    assert isinstance(id_col.type, BigInteger)
    assert id_col.primary_key is True


def test_password_hash_max_length() -> None:
    col = DemoUser.__mapper__.columns["password_hash"]
    assert isinstance(col.type, String)
    assert col.type.length == 255
