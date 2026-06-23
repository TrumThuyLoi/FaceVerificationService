"""Demo default constants (PLAN dev passwords)."""

from app.demo.defaults import DEMO_CFBD_DRIVER_ID_SMOKE, DEMO_DEFAULT_DRIVER_PASSWORD


def test_default_driver_password_is_eight_chars() -> None:
    assert DEMO_DEFAULT_DRIVER_PASSWORD == "12345678"
    assert len(DEMO_DEFAULT_DRIVER_PASSWORD) >= 8


def test_cfbd_smoke_driver_id_matches_manifest() -> None:
    assert DEMO_CFBD_DRIVER_ID_SMOKE == "D0001"
