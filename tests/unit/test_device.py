"""CPU-only device resolution (ADR-1)."""

from app.core.device import INFERENCE_DEVICE, resolve_device


def test_resolve_device_always_cpu() -> None:
    assert INFERENCE_DEVICE == "cpu"
    assert resolve_device() == "cpu"
