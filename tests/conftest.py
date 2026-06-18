"""Shared pytest fixtures."""

from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "images"
MINIMAL_JPEG = (FIXTURES_DIR / "minimal.jpg").read_bytes()
VERIFY_FACE_JPEG = (FIXTURES_DIR / "verify_face.jpg").read_bytes()

# Legacy 22-byte stub — fails cv2.imdecode (INVALID_IMAGE tests).
UNDECODABLE_JPEG = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xd9"
)


def blank_jpeg_bytes(*, width: int = 640, height: int = 480) -> bytes:
    """Valid decodable JPEG with no face (for NO_FACE_DETECTED tests)."""
    image = np.full((height, width, 3), 128, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    return encoded.tobytes()


@pytest.fixture
def api_key() -> str:
    """API key used in protected-endpoint tests."""
    return "test-api-key"


@pytest.fixture
def client_with_api_key(api_key: str, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Client with API_KEY configured in the environment."""
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()
