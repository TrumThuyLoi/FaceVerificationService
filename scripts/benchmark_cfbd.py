#!/usr/bin/env python3
"""Run CFBD accuracy/latency benchmark and log FAR/FRR/BPCER (PLAN Phase 8 — 8.3)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.benchmark.runner import (  # noqa: E402
    BenchmarkConfig,
    format_benchmark_report,
    run_cfbd_benchmark,
    write_benchmark_json,
)

DEFAULT_JSON = ROOT / "data" / "benchmark_cfbd_latest.json"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark verify accuracy (FAR/FRR/BPCER/EER) and latency on CFBD."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Manifest CSV (default: data/manifest.csv)",
    )
    parser.add_argument(
        "--max-identities",
        type=int,
        default=None,
        help="Limit number of CFBD models (debug/quick run)",
    )
    parser.add_argument(
        "--face-match-threshold",
        type=float,
        default=None,
        help="Override FACE_MATCH_THRESHOLD for reporting",
    )
    parser.add_argument(
        "--anti-spoof-threshold",
        type=float,
        default=None,
        help="Override ANTI_SPOOF_THRESHOLD for reporting",
    )
    parser.add_argument(
        "--latency-warmup",
        type=int,
        default=10,
        help="Warmup verify requests before latency measurement",
    )
    parser.add_argument(
        "--latency-samples",
        type=int,
        default=100,
        help="Number of latency samples after warmup",
    )
    parser.add_argument(
        "--skip-latency",
        action="store_true",
        help="Skip latency measurement",
    )
    parser.add_argument(
        "--skip-accuracy",
        action="store_true",
        help="Skip accuracy measurement (latency-only run)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=DEFAULT_JSON,
        help=f"Write machine-readable report (default: {DEFAULT_JSON.relative_to(ROOT)})",
    )
    parser.add_argument(
        "--no-json",
        action="store_true",
        help="Do not write JSON report",
    )
    parser.add_argument(
        "--fail-on-gate",
        action="store_true",
        help="Exit 1 when any docs/TESTING.md §4.2 gate fails",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    config = BenchmarkConfig(
        manifest_path=args.manifest,
        max_identities=args.max_identities,
        latency_warmup=args.latency_warmup,
        latency_samples=args.latency_samples,
        face_match_threshold=args.face_match_threshold,
        anti_spoof_threshold=args.anti_spoof_threshold,
        skip_latency=args.skip_latency,
        skip_accuracy=args.skip_accuracy,
    )

    try:
        result = run_cfbd_benchmark(config)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    report = format_benchmark_report(result)
    print(report)

    if not args.no_json:
        write_benchmark_json(result, args.json_out.resolve())
        print(f"\nWrote JSON report: {args.json_out.resolve()}")

    if args.fail_on_gate and not all(result.gates.values()):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
