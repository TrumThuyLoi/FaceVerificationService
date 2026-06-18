"""Pytest entry for CFBD benchmark (manual / pre-release)."""

from __future__ import annotations

import os

import pytest

from tests.benchmark.runner import BenchmarkConfig, format_benchmark_report, run_cfbd_benchmark
from tests.datasets.cfbd import is_dataset_available

pytestmark = [pytest.mark.benchmark, pytest.mark.dataset]


@pytest.fixture(scope="module")
def require_cfbd_benchmark() -> None:
    if not is_dataset_available():
        pytest.skip(
            "CFBD not found — download from https://osf.io/nb963/overview "
            "and extract to data/CFBD/ or set DATASET_CFBD_PATH"
        )


def test_cfbd_benchmark_accuracy_and_latency(require_cfbd_benchmark: None) -> None:
    """Run CFBD benchmark; logs FAR/FRR/BPCER/EER and latency (no CI gate by default)."""
    full = os.environ.get("BENCHMARK_FULL", "").strip().lower() in {"1", "true", "yes"}
    quick = not full
    config = BenchmarkConfig(
        max_identities=5 if quick else None,
        latency_warmup=3 if quick else 10,
        latency_samples=10 if quick else 100,
        skip_latency=quick and os.environ.get("BENCHMARK_SKIP_LATENCY", "") == "1",
    )

    result = run_cfbd_benchmark(config)
    report = format_benchmark_report(result)
    print("\n" + report)

    assert result.accuracy.genuine_count > 0
    assert result.accuracy.impostor_count > 0
    assert result.accuracy.live_count > 0

    if os.environ.get("BENCHMARK_ENFORCE_GATES", "").strip().lower() in {"1", "true", "yes"}:
        assert result.gates["far"], f"FAR gate failed: {result.accuracy.far_at():.4%}"
        eer_value, _ = result.accuracy.eer()
        assert result.gates["eer"], f"EER gate failed: {eer_value:.4%}"
        assert result.gates["bpcer"], f"BPCER gate failed: {result.accuracy.bpcer_at():.4%}"
