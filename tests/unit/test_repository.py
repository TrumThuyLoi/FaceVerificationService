"""Unit tests for DriverRepository and audit repositories (mock session)."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from app.db.models import Driver, RegisterRequest, VerifyRequest
from app.db.repository import DriverRepository, RegisterRequestRepository, VerifyRequestRepository

REQUEST_ID = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


@pytest.fixture
def mock_session() -> MagicMock:
    return MagicMock()


def test_driver_repository_exists_true(mock_session: MagicMock) -> None:
    mock_session.scalar.return_value = Driver(
        driver_id="D001",
        full_name="Test",
        reference_image_path="D001/reference.jpg",
        reference_embedding=[0.0] * 512,
    )
    repo = DriverRepository(mock_session)

    assert repo.exists("D001") is True
    mock_session.scalar.assert_called_once()


def test_driver_repository_exists_false(mock_session: MagicMock) -> None:
    mock_session.scalar.return_value = None
    repo = DriverRepository(mock_session)

    assert repo.exists("D999") is False


def test_driver_repository_get_reference_embedding(mock_session: MagicMock) -> None:
    embedding = [0.1, 0.2, 0.3]
    mock_session.scalar.return_value = Driver(
        driver_id="D001",
        full_name="Test",
        reference_image_path="D001/reference.jpg",
        reference_embedding=embedding,
    )
    repo = DriverRepository(mock_session)

    assert repo.get_reference_embedding("D001") == embedding


def test_driver_repository_create_adds_and_flushes(mock_session: MagicMock) -> None:
    repo = DriverRepository(mock_session)
    embedding = [0.0] * 512

    driver = repo.create(
        driver_id="D001",
        full_name="Nguyen Van A",
        reference_image_path="D001/reference.jpg",
        reference_embedding=embedding,
    )

    assert isinstance(driver, Driver)
    assert driver.driver_id == "D001"
    mock_session.add.assert_called_once_with(driver)
    mock_session.flush.assert_called_once()


def test_verify_request_repository_create(mock_session: MagicMock) -> None:
    repo = VerifyRequestRepository(mock_session)

    row = repo.create(
        request_id=REQUEST_ID,
        driver_id="D001",
        error_code="DRIVER_NOT_FOUND",
        processing_time_ms=0,
    )

    assert isinstance(row, VerifyRequest)
    assert row.request_id == REQUEST_ID
    assert row.error_code == "DRIVER_NOT_FOUND"
    mock_session.add.assert_called_once_with(row)
    mock_session.flush.assert_called_once()


def test_verify_request_repository_get_by_request_id(mock_session: MagicMock) -> None:
    expected = VerifyRequest(
        request_id=REQUEST_ID,
        driver_id="D001",
        final_result="verified",
        processing_time_ms=42,
    )
    mock_session.scalar.return_value = expected
    repo = VerifyRequestRepository(mock_session)

    assert repo.get_by_request_id(REQUEST_ID) is expected


def test_register_request_repository_create(mock_session: MagicMock) -> None:
    repo = RegisterRequestRepository(mock_session)

    row = repo.create(
        request_id=REQUEST_ID,
        driver_id="D001",
        full_name="Nguyen Van A",
        final_result="registered",
        processing_time_ms=55,
    )

    assert isinstance(row, RegisterRequest)
    assert row.full_name == "Nguyen Van A"
    assert row.final_result == "registered"
    mock_session.add.assert_called_once_with(row)
    mock_session.flush.assert_called_once()
