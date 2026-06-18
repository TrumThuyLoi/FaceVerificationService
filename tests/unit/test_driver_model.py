"""Driver ORM model — metadata and column mapping."""

from sqlalchemy import BigInteger, String

from app.db.models import Driver


def test_driver_table_name() -> None:
    assert Driver.__tablename__ == "drivers"


def test_driver_columns() -> None:
    columns = Driver.__mapper__.columns
    expected = {
        "id",
        "driver_id",
        "full_name",
        "reference_image_path",
        "reference_embedding",
        "created_at",
        "updated_at",
    }
    assert expected == set(columns.keys())


def test_driver_id_unique() -> None:
    names = {c.name for c in Driver.__table__.constraints if getattr(c, "name", None)}
    assert "uq_drivers_driver_id" in names


def test_driver_id_max_length() -> None:
    assert isinstance(Driver.__mapper__.columns["driver_id"].type, String)
    assert Driver.__mapper__.columns["driver_id"].type.length == 64


def test_reference_embedding_vector_dim() -> None:
    emb_col = Driver.__mapper__.columns["reference_embedding"]
    assert emb_col.type.dim == 512  # pgvector Vector(512)


def test_driver_primary_key_is_bigint() -> None:
    id_col = Driver.__mapper__.columns["id"]
    assert isinstance(id_col.type, BigInteger)
    assert id_col.primary_key is True
