"""Verify latency profiling on the standard fixture (PLAN Phase 9 — 9.2)."""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np
from sqlalchemy import delete, desc, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.models import Driver, VerifyRequest
from app.db.session import get_engine, get_session_factory
from app.services.face_verification_service import FaceVerificationService
from tests.benchmark.metrics import LatencyReport
from tests.benchmark.pipeline import (
    BenchmarkPipeline,
    load_benchmark_pipeline,
    shutdown_benchmark_pipeline,
)
from tests.conftest import FIXTURES_DIR

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE = FIXTURES_DIR / "verify_face.jpg"
DEFAULT_JSON = REPO_ROOT / "data" / "profile_verify_latency_latest.json"
DEFAULT_DOCKER_BASE_URL = "http://localhost:8000"
PROFILE_DRIVER_ID = "LATENCY_PROFILE"


@dataclass(frozen=True)
class ProfileConfig:
    fixture_path: Path = DEFAULT_FIXTURE
    warmup_count: int = 10
    sample_count: int = 100
    docker_base_url: str | None = None
    docker_api_key: str | None = None
    skip_docker: bool = False


@dataclass(frozen=True)
class VerifyLatencyResult:
    fixture: str
    device: str
    warmup_count: int
    sample_count: int
    host_pipeline: LatencyReport | None
    host_orchestrator_ms: np.ndarray
    docker_audit_ms: np.ndarray | None
    docker_base_url: str | None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "fixture": self.fixture,
            "device": self.device,
            "warmup_count": self.warmup_count,
            "sample_count": self.sample_count,
        }
        if self.host_pipeline is not None:
            pipeline = self.host_pipeline
            payload["host_pipeline"] = {
                "warmup_count": pipeline.warmup_count,
                "sample_count": pipeline.sample_count,
                "total_ms": pipeline.summary_ms(pipeline.total_ms),
                "detect_ms": pipeline.summary_ms(pipeline.detect_ms),
                "anti_spoof_ms": pipeline.summary_ms(pipeline.anti_spoof_ms),
                "align_ms": pipeline.summary_ms(pipeline.align_ms),
                "embed_ms": pipeline.summary_ms(pipeline.embed_ms),
                "match_ms": pipeline.summary_ms(pipeline.match_ms),
            }
        if self.host_orchestrator_ms.size > 0:
            summary = LatencyReport(
                warmup_count=self.warmup_count,
                sample_count=int(self.host_orchestrator_ms.size),
                total_ms=self.host_orchestrator_ms,
                detect_ms=np.array([]),
                anti_spoof_ms=np.array([]),
                align_ms=np.array([]),
                embed_ms=np.array([]),
                match_ms=np.array([]),
            )
            payload["host_orchestrator_ms"] = summary.summary_ms(self.host_orchestrator_ms)
        if self.docker_audit_ms is not None and self.docker_audit_ms.size > 0:
            summary = LatencyReport(
                warmup_count=self.warmup_count,
                sample_count=int(self.docker_audit_ms.size),
                total_ms=self.docker_audit_ms,
                detect_ms=np.array([]),
                anti_spoof_ms=np.array([]),
                align_ms=np.array([]),
                embed_ms=np.array([]),
                match_ms=np.array([]),
            )
            payload["docker"] = {
                "base_url": self.docker_base_url,
                "audit_processing_time_ms": summary.summary_ms(self.docker_audit_ms),
            }
        elif self.docker_base_url is not None:
            payload["docker"] = {"base_url": self.docker_base_url, "audit_processing_time_ms": None}
        return payload


def _load_fixture_rgb(path: Path) -> np.ndarray:
    image_bgr = cv2.imread(str(path))
    if image_bgr is None:
        raise RuntimeError(f"Cannot read fixture image: {path}")
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _stack_reachable(base_url: str) -> bool:
    try:
        response = httpx.get(f"{base_url.rstrip('/')}/health", timeout=3.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False


def profile_host_pipeline(
    pipeline: BenchmarkPipeline,
    *,
    fixture_path: Path,
    warmup_count: int,
    sample_count: int,
) -> LatencyReport:
    reference = pipeline.extract(fixture_path)
    if reference is None:
        raise RuntimeError(f"No detectable face in fixture: {fixture_path}")

    totals: list[float] = []
    detect: list[float] = []
    anti_spoof: list[float] = []
    align: list[float] = []
    embed: list[float] = []
    match: list[float] = []

    iterations = warmup_count + sample_count
    for index in range(iterations):
        timings = pipeline.timed_verify_stages(
            fixture_path,
            reference.embedding,
        )
        if timings is None:
            raise RuntimeError(f"Fixture verify failed at iteration {index}: {fixture_path}")
        if index < warmup_count:
            continue
        totals.append(timings["total_ms"])
        detect.append(timings["detect_ms"])
        anti_spoof.append(timings["anti_spoof_ms"])
        align.append(timings["align_ms"])
        embed.append(timings["embed_ms"])
        match.append(timings["match_ms"])

    return LatencyReport(
        warmup_count=warmup_count,
        sample_count=len(totals),
        total_ms=np.asarray(totals, dtype=np.float64),
        detect_ms=np.asarray(detect, dtype=np.float64),
        anti_spoof_ms=np.asarray(anti_spoof, dtype=np.float64),
        align_ms=np.asarray(align, dtype=np.float64),
        embed_ms=np.asarray(embed, dtype=np.float64),
        match_ms=np.asarray(match, dtype=np.float64),
    )


def profile_host_orchestrator(
    pipeline: BenchmarkPipeline,
    *,
    fixture_path: Path,
    warmup_count: int,
    sample_count: int,
) -> np.ndarray:
    image_rgb = _load_fixture_rgb(fixture_path)
    reference = pipeline.extract(fixture_path)
    if reference is None:
        raise RuntimeError(f"No detectable face in fixture: {fixture_path}")

    class _StaticRepo:
        def __init__(self, embedding: np.ndarray) -> None:
            self._embedding = embedding.tolist()

        def exists(self, driver_id: str) -> bool:
            return True

        def get_reference_embedding(self, driver_id: str) -> list[float] | None:
            return self._embedding

    service = FaceVerificationService(
        face_detector=pipeline.detector,
        anti_spoofing=pipeline.anti_spoof,
        face_alignment=pipeline.alignment,
        face_embedding=pipeline.embedding,
        face_matching=pipeline.matching,
        anti_spoof_threshold=pipeline.anti_spoof_threshold,
    )
    repo = _StaticRepo(reference.embedding)

    samples: list[float] = []
    iterations = warmup_count + sample_count
    for index in range(iterations):
        outcome = service.verify(
            driver_id=PROFILE_DRIVER_ID,
            image_rgb=image_rgb,
            driver_repository=repo,
        )
        if not outcome.success or outcome.processing_time_ms is None:
            raise RuntimeError(
                f"Orchestrator verify failed at iteration {index}: "
                f"success={outcome.success} error={outcome.error}"
            )
        if index < warmup_count:
            continue
        samples.append(float(outcome.processing_time_ms))

    return np.asarray(samples, dtype=np.float64)


def _delete_profile_driver() -> None:
    if not _postgres_available():
        return
    session = get_session_factory()()
    try:
        session.execute(delete(Driver).where(Driver.driver_id == PROFILE_DRIVER_ID))
        session.commit()
    except SQLAlchemyError:
        session.rollback()
    finally:
        session.close()


def _ensure_docker_driver(
    client: httpx.Client,
    *,
    fixture_bytes: bytes,
    api_key: str,
) -> None:
    _delete_profile_driver()
    headers = {"X-API-Key": api_key}
    response = client.post(
        "/drivers/register",
        data={"driver_id": PROFILE_DRIVER_ID, "full_name": "Latency Profile"},
        files={"image": ("reference.jpg", fixture_bytes, "image/jpeg")},
        headers=headers,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Docker register failed: HTTP {response.status_code} {response.text[:400]}")
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(f"Docker register failed: {body.get('error')}")


def _latest_audit_processing_ms(driver_id: str) -> float | None:
    if not _postgres_available():
        return None
    session = get_session_factory()()
    try:
        row = session.scalar(
            select(VerifyRequest.processing_time_ms)
            .where(VerifyRequest.driver_id == driver_id)
            .order_by(desc(VerifyRequest.created_at))
            .limit(1)
        )
        return float(row) if row is not None else None
    finally:
        session.close()


def profile_docker_stack(
    *,
    base_url: str,
    api_key: str,
    fixture_path: Path,
    warmup_count: int,
    sample_count: int,
) -> np.ndarray:
    if not _stack_reachable(base_url):
        raise RuntimeError(f"Docker stack not reachable at {base_url}")

    fixture_bytes = fixture_path.read_bytes()
    samples: list[float] = []

    with httpx.Client(base_url=base_url.rstrip("/"), timeout=120.0) as client:
        _ensure_docker_driver(client, fixture_bytes=fixture_bytes, api_key=api_key)
        headers = {"X-API-Key": api_key}
        iterations = warmup_count + sample_count

        for index in range(iterations):
            response = client.post(
                "/verify",
                data={"driver_id": PROFILE_DRIVER_ID},
                files={"image": ("probe.jpg", fixture_bytes, "image/jpeg")},
                headers=headers,
            )
            if response.status_code != 200:
                raise RuntimeError(
                    f"Docker verify failed: HTTP {response.status_code} {response.text[:400]}"
                )
            body = response.json()
            if not body.get("success"):
                raise RuntimeError(f"Docker verify pipeline failed: {body.get('error')}")

            # Brief pause so audit row is visible when polling Postgres from host.
            time.sleep(0.05)
            audit_ms = _latest_audit_processing_ms(PROFILE_DRIVER_ID)
            if audit_ms is None:
                raise RuntimeError(
                    "Could not read verify_requests.processing_time_ms — "
                    "is Postgres reachable from host (.env DATABASE_URL)?"
                )
            if index < warmup_count:
                continue
            samples.append(audit_ms)

    return np.asarray(samples, dtype=np.float64)


def run_verify_latency_profile(config: ProfileConfig | None = None) -> VerifyLatencyResult:
    cfg = config or ProfileConfig()
    fixture_path = cfg.fixture_path.expanduser().resolve()
    if not fixture_path.is_file():
        raise RuntimeError(f"Fixture not found: {fixture_path}")

    pipeline = load_benchmark_pipeline()
    try:
        host_pipeline = profile_host_pipeline(
            pipeline,
            fixture_path=fixture_path,
            warmup_count=cfg.warmup_count,
            sample_count=cfg.sample_count,
        )
        host_orchestrator = profile_host_orchestrator(
            pipeline,
            fixture_path=fixture_path,
            warmup_count=cfg.warmup_count,
            sample_count=cfg.sample_count,
        )
    finally:
        shutdown_benchmark_pipeline()

    docker_samples: np.ndarray | None = None
    docker_url: str | None = None
    if not cfg.skip_docker:
        docker_url = (cfg.docker_base_url or os.environ.get("SMOKE_BASE_URL") or DEFAULT_DOCKER_BASE_URL).rstrip("/")
        api_key = cfg.docker_api_key or get_settings().api_key or "dev-api-key-change-me"
        try:
            docker_samples = profile_docker_stack(
                base_url=docker_url,
                api_key=api_key,
                fixture_path=fixture_path,
                warmup_count=cfg.warmup_count,
                sample_count=cfg.sample_count,
            )
        except RuntimeError as exc:
            logger.warning("Docker latency profile skipped: %s", exc)
            docker_url = docker_url

    return VerifyLatencyResult(
        fixture=str(fixture_path.relative_to(REPO_ROOT)),
        device="cpu",
        warmup_count=cfg.warmup_count,
        sample_count=cfg.sample_count,
        host_pipeline=host_pipeline,
        host_orchestrator_ms=host_orchestrator,
        docker_audit_ms=docker_samples,
        docker_base_url=docker_url,
    )


def format_verify_latency_report(result: VerifyLatencyResult) -> str:
    lines = [
        "=== Verify latency profile (CPU) ===",
        f"Fixture : {result.fixture}",
        f"Device  : {result.device}",
        f"Warmup  : {result.warmup_count}",
        f"Samples : {result.sample_count}",
        "",
        "--- Host — pipeline stages (post-warmup) ---",
    ]

    if result.host_pipeline is not None:
        pipeline = result.host_pipeline
        total = pipeline.summary_ms(pipeline.total_ms)
        lines.append(
            f"Total   : mean={total['mean']:.1f} p50={total['p50']:.1f} p95={total['p95']:.1f} ms "
            f"(n={pipeline.sample_count})"
        )
        for label, values in (
            ("Detect", pipeline.detect_ms),
            ("Anti-spoof", pipeline.anti_spoof_ms),
            ("Align", pipeline.align_ms),
            ("Embed", pipeline.embed_ms),
            ("Match", pipeline.match_ms),
        ):
            summary = pipeline.summary_ms(values)
            lines.append(
                f"{label:<11}: mean={summary['mean']:.1f} p50={summary['p50']:.1f} "
                f"p95={summary['p95']:.1f} ms"
            )

    if result.host_orchestrator_ms.size > 0:
        orch = LatencyReport(
            warmup_count=result.warmup_count,
            sample_count=int(result.host_orchestrator_ms.size),
            total_ms=result.host_orchestrator_ms,
            detect_ms=np.array([]),
            anti_spoof_ms=np.array([]),
            align_ms=np.array([]),
            embed_ms=np.array([]),
            match_ms=np.array([]),
        )
        summary = orch.summary_ms(result.host_orchestrator_ms)
        lines.extend(
            [
                "",
                "--- Host — orchestrator audit budget (processing_time_ms) ---",
                f"Total   : mean={summary['mean']:.1f} p50={summary['p50']:.1f} "
                f"p95={summary['p95']:.1f} ms (n={int(result.host_orchestrator_ms.size)})",
            ]
        )

    if result.docker_audit_ms is not None and result.docker_audit_ms.size > 0:
        docker = LatencyReport(
            warmup_count=result.warmup_count,
            sample_count=int(result.docker_audit_ms.size),
            total_ms=result.docker_audit_ms,
            detect_ms=np.array([]),
            anti_spoof_ms=np.array([]),
            align_ms=np.array([]),
            embed_ms=np.array([]),
            match_ms=np.array([]),
        )
        summary = docker.summary_ms(result.docker_audit_ms)
        lines.extend(
            [
                "",
                f"--- Docker stack ({result.docker_base_url}) — audit processing_time_ms ---",
                f"Total   : mean={summary['mean']:.1f} p50={summary['p50']:.1f} "
                f"p95={summary['p95']:.1f} ms (n={int(result.docker_audit_ms.size)})",
            ]
        )
    elif result.docker_base_url is not None:
        lines.extend(
            [
                "",
                f"--- Docker stack ({result.docker_base_url}) ---",
                "(skipped — stack or Postgres unavailable)",
            ]
        )

    lines.append("")
    lines.append("No SLA — informational only (docs/TESTING.md §4.3).")
    return "\n".join(lines)


def write_verify_latency_json(result: VerifyLatencyResult, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result.to_dict(), handle, indent=2)
        handle.write("\n")
