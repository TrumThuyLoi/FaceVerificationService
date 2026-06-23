"""Demo username normalization (preserve driver_id casing)."""

from app.demo.defaults import DEMO_CFBD_DRIVER_ID_SMOKE
from app.demo.validation import normalize_username, validate_username


def test_normalize_username_preserves_case() -> None:
    assert normalize_username(f"  {DEMO_CFBD_DRIVER_ID_SMOKE}  ") == DEMO_CFBD_DRIVER_ID_SMOKE
    assert normalize_username("vuhongquang") == "vuhongquang"


def test_validate_username_accepts_driver_id_style() -> None:
    assert validate_username(DEMO_CFBD_DRIVER_ID_SMOKE) is None
    assert validate_username("D0002") is None
