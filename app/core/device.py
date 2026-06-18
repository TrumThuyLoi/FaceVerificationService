"""Inference device label — CPU-only (ADR-1)."""

INFERENCE_DEVICE = "cpu"


def resolve_device() -> str:
    """Return inference device label (always ``cpu``)."""
    return INFERENCE_DEVICE
