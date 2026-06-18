"""Pytest entry for verify latency profile (manual / pre-release)."""

from __future__ import annotations

import os

import pytest

from tests.benchmark.verify_latency import (
    ProfileConfig,
    format_verify_latency_report,
    run_verify_latency_profile,
)
from tests.conftest import FIXTURES_DIR

pytestmark = [pytest.mark.benchmark, pytest.mark.dataset]

VERIFY_FACE = FIXTURES_DIR / "verify_face.jpg"


@pytest.fixture(scope="module")
def require_verify_fixture() -> None:
    if not VERIFY_FACE.is_file():
        pytest.skip(f"Missing standard fixture: {VERIFY_FACE}")


def test_verify_latency_profile_standard_fixture(require_verify_fixture: None) -> None:
    """Profile verify latency on verify_face.jpg; logs stage breakdown (no SLA gate)."""
    quick = os.environ.get("PROFILE_FULL", "").strip().lower() not in {"1", "true", "yes"}
    config = ProfileConfig(
        fixture_path=VERIFY_FACE,
        warmup_count=2 if quick else 10,
        sample_count=5 if quick else 100,
        skip_docker=quick or os.environ.get("PROFILE_SKIP_DOCKER", "") == "1",
    )

    result = run_verify_latency_profile(config)
    report = format_verify_latency_report(result)
    print("\n" + report)

    assert result.host_pipeline is not None
    assert result.host_pipeline.sample_count > 0
    assert result.host_orchestrator_ms.size > 0
