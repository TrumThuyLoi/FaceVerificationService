"""Docker stack verify latency — audit processing_time_ms (PLAN 9.2)."""

from __future__ import annotations

import os

import httpx
import numpy as np
import pytest

from app.core.config import get_settings
from tests.benchmark.metrics import LatencyReport
from tests.benchmark.verify_latency import format_verify_latency_report, profile_docker_stack
from tests.benchmark.verify_latency import VerifyLatencyResult
from tests.conftest import FIXTURES_DIR

pytestmark = [pytest.mark.integration, pytest.mark.docker, pytest.mark.benchmark]

REPO_ROOT = FIXTURES_DIR.parents[1]
VERIFY_FACE = FIXTURES_DIR / "verify_face.jpg"
BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://localhost:8000").rstrip("/")
API_KEY = get_settings().api_key or "dev-api-key-change-me"


def _stack_reachable() -> bool:
    try:
        response = httpx.get(f"{BASE_URL}/health", timeout=3.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False


@pytest.fixture(scope="module")
def require_docker_stack() -> None:
    if not VERIFY_FACE.is_file():
        pytest.skip(f"Missing fixture: {VERIFY_FACE}")
    if not _stack_reachable():
        pytest.skip(f"Stack not reachable at {BASE_URL} — run docker compose up first")


def test_docker_verify_latency_audit_ms(require_docker_stack: None) -> None:
    """Measure verify audit processing_time_ms on live Docker stack."""
    warmup = 3
    samples = profile_docker_stack(
        base_url=BASE_URL,
        api_key=API_KEY,
        fixture_path=VERIFY_FACE,
        warmup_count=warmup,
        sample_count=10,
    )
    assert samples.size == 10
    assert all(value >= 0 for value in samples)

    summary = LatencyReport(
        warmup_count=warmup,
        sample_count=int(samples.size),
        total_ms=samples,
        detect_ms=np.array([]),
        anti_spoof_ms=np.array([]),
        align_ms=np.array([]),
        embed_ms=np.array([]),
        match_ms=np.array([]),
    ).summary_ms(samples)

    result = VerifyLatencyResult(
        fixture=str(VERIFY_FACE.relative_to(REPO_ROOT)),
        device="cpu",
        warmup_count=warmup,
        sample_count=10,
        host_pipeline=None,
        host_orchestrator_ms=np.array([], dtype=np.float64),
        docker_audit_ms=samples,
        docker_base_url=BASE_URL,
    )
    print("\n" + format_verify_latency_report(result))
    print(f"Docker audit summary: mean={summary['mean']:.1f} p50={summary['p50']:.1f} ms")
