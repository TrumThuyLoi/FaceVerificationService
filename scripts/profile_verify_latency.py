#!/usr/bin/env python3
"""Profile verify latency per pipeline stage on CPU (PLAN Phase 9 — 9.2)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.benchmark.verify_latency import (  # noqa: E402
    DEFAULT_FIXTURE,
    DEFAULT_JSON,
    ProfileConfig,
    format_verify_latency_report,
    run_verify_latency_profile,
    write_verify_latency_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Profile POST /verify latency on standard fixture (CPU, no SLA)."
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help=f"JPEG fixture (default: {DEFAULT_FIXTURE.relative_to(ROOT)})",
    )
    parser.add_argument("--warmup", type=int, default=10, help="Warmup iterations")
    parser.add_argument("--samples", type=int, default=100, help="Measured samples after warmup")
    parser.add_argument(
        "--docker-base-url",
        default=None,
        help="Docker stack URL for audit processing_time_ms (default: SMOKE_BASE_URL or localhost:8000)",
    )
    parser.add_argument(
        "--skip-docker",
        action="store_true",
        help="Skip Docker stack measurement",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=DEFAULT_JSON,
        help=f"Write JSON report (default: {DEFAULT_JSON.relative_to(ROOT)})",
    )
    parser.add_argument("--no-json", action="store_true", help="Do not write JSON report")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    config = ProfileConfig(
        fixture_path=args.fixture,
        warmup_count=args.warmup,
        sample_count=args.samples,
        docker_base_url=args.docker_base_url,
        skip_docker=args.skip_docker,
    )

    try:
        result = run_verify_latency_profile(config)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(format_verify_latency_report(result))

    if not args.no_json:
        write_verify_latency_json(result, args.json_out.resolve())
        print(f"Wrote JSON report: {args.json_out.resolve()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
