"""SQLAlchemy ORM models — see docs/DATABASE.md."""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


# Registry of ORM models (Phase 2 — PLAN.md §371). Import order registers metadata on Base.
class Driver(Base):
    """Registered driver with reference image key and embedding (docs/DATABASE.md §drivers)."""

    __tablename__ = "drivers"
    __table_args__ = (
        UniqueConstraint("driver_id", name="uq_drivers_driver_id"),
        Index("idx_drivers_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    driver_id: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    reference_image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    reference_embedding: Mapped[list[float]] = mapped_column(Vector(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class VerifyRequest(Base):
    """Audit log for POST /verify (docs/DATABASE.md §verify_requests)."""

    __tablename__ = "verify_requests"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_verify_requests_request_id"),
        Index("idx_verify_requests_driver_id", "driver_id"),
        Index("idx_verify_requests_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    driver_id: Mapped[str] = mapped_column(String(64), nullable=False)
    input_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    live_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class RegisterRequest(Base):
    """Audit log for POST /drivers/register (docs/DATABASE.md §register_requests)."""

    __tablename__ = "register_requests"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_register_requests_request_id"),
        Index("idx_register_requests_driver_id", "driver_id"),
        Index("idx_register_requests_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    driver_id: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    input_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    final_result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class DemoUser(Base):
    """Demo Web UI account — username/password (docs/DATABASE.md §demo_users)."""

    __tablename__ = "demo_users"
    __table_args__ = (UniqueConstraint("username", name="uq_demo_users_username"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, server_default="user")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


ORM_MODELS: tuple[type[Driver], type[VerifyRequest], type[RegisterRequest], type[DemoUser]] = (
    Driver,
    VerifyRequest,
    RegisterRequest,
    DemoUser,
)
