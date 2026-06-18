"""Run CFBD accuracy and latency benchmarks from ``data/manifest.csv``."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from app.services.face_matching_service import FaceMatchingService
from tests.benchmark.manifest import (
    ManifestBundle,
    ManifestEntry,
    entry_image_path,
    load_manifest,
    resolve_manifest_path,
)
from tests.benchmark.metrics import AccuracyReport, AccuracyThresholds, LatencyReport
from tests.benchmark.pipeline import (
    BenchmarkPipeline,
    ExtractedFace,
    load_benchmark_pipeline,
    shutdown_benchmark_pipeline,
)
from tests.datasets.cfbd import is_dataset_available

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BenchmarkConfig:
    manifest_path: Path | None = None
    max_identities: int | None = None
    latency_warmup: int = 10
    latency_samples: int = 100
    face_match_threshold: float | None = None
    anti_spoof_threshold: float | None = None
    skip_latency: bool = False
    skip_accuracy: bool = False


@dataclass(frozen=True)
class BenchmarkResult:
    dataset: str
    manifest_path: str
    model_count: int
    probe_count: int
    accuracy: AccuracyReport
    latency: LatencyReport | None
    gates: dict[str, bool]
    thresholds: AccuracyThresholds

    def to_dict(self) -> dict:
        eer_value, eer_threshold = self.accuracy.eer()
        payload = {
            "dataset": self.dataset,
            "manifest_path": self.manifest_path,
            "model_count": self.model_count,
            "probe_count": self.probe_count,
            "thresholds": asdict(self.thresholds),
            "accuracy": {
                "face_match_threshold": self.accuracy.face_match_threshold,
                "anti_spoof_threshold": self.accuracy.anti_spoof_threshold,
                "genuine_count": self.accuracy.genuine_count,
                "impostor_count": self.accuracy.impostor_count,
                "live_count": self.accuracy.live_count,
                "far": self.accuracy.far_at(),
                "frr": self.accuracy.frr_at(),
                "eer": eer_value,
                "eer_threshold": eer_threshold,
                "bpcer": self.accuracy.bpcer_at(),
                "skipped_no_face": self.accuracy.skipped_no_face,
                "skipped_other": self.accuracy.skipped_other,
            },
            "gates": self.gates,
        }
        if self.latency is not None:
            latency = self.latency
            payload["latency"] = {
                "warmup_count": latency.warmup_count,
                "sample_count": latency.sample_count,
                "total_ms": latency.summary_ms(latency.total_ms),
                "detect_ms": latency.summary_ms(latency.detect_ms),
                "anti_spoof_ms": latency.summary_ms(latency.anti_spoof_ms),
                "align_ms": latency.summary_ms(latency.align_ms),
                "embed_ms": latency.summary_ms(latency.embed_ms),
                "match_ms": latency.summary_ms(latency.match_ms),
            }
        return payload


def _filter_manifest(bundle: ManifestBundle, max_identities: int | None) -> ManifestBundle:
    if max_identities is None or max_identities <= 0:
        return bundle
    keep = bundle.identities[:max_identities]
    references = {identity: bundle.references[identity] for identity in keep}
    probes = {identity: bundle.probes_by_identity[identity] for identity in keep}
    entries: list[ManifestEntry] = []
    for identity in keep:
        entries.append(references[identity])
        entries.extend(probes[identity])
    return ManifestBundle(entries=tuple(entries), references=references, probes_by_identity=probes)


def _extract_or_cache(
    pipeline: BenchmarkPipeline,
    path: Path,
    cache: dict[str, ExtractedFace | None],
) -> ExtractedFace | None:
    key = str(path)
    if key not in cache:
        cache[key] = pipeline.extract(path)
    return cache[key]


def run_accuracy_benchmark(
    pipeline: BenchmarkPipeline,
    bundle: ManifestBundle,
) -> AccuracyReport:
    cache: dict[str, ExtractedFace | None] = {}
    reference_embeddings: dict[str, np.ndarray] = {}
    skipped_no_face = 0
    skipped_other = 0

    for identity, entry in bundle.references.items():
        extracted = _extract_or_cache(pipeline, entry_image_path(entry), cache)
        if extracted is None:
            skipped_no_face += 1
            logger.warning("Reference has no face: identity=%s path=%s", identity, entry.path)
            continue
        reference_embeddings[identity] = extracted.embedding

    genuine_scores: list[float] = []
    impostor_scores: list[float] = []
    live_scores: list[float] = []

    for identity, probes in bundle.probes_by_identity.items():
        reference = reference_embeddings.get(identity)
        if reference is None:
            skipped_other += len(probes)
            continue

        for probe_entry in probes:
            extracted = _extract_or_cache(pipeline, entry_image_path(probe_entry), cache)
            if extracted is None:
                skipped_no_face += 1
                continue

            live_scores.append(extracted.live_score)
            similarity = FaceMatchingService.cosine_similarity(
                extracted.embedding,
                reference,
            )
            genuine_scores.append(similarity)

            for other_identity, other_reference in reference_embeddings.items():
                if other_identity == identity:
                    continue
                impostor_scores.append(
                    FaceMatchingService.cosine_similarity(
                        extracted.embedding,
                        other_reference,
                    )
                )

    for identity, entry in bundle.references.items():
        extracted = cache.get(str(entry_image_path(entry)))
        if extracted is not None:
            live_scores.append(extracted.live_score)

    return AccuracyReport(
        genuine_scores=np.asarray(genuine_scores, dtype=np.float64),
        impostor_scores=np.asarray(impostor_scores, dtype=np.float64),
        live_scores=np.asarray(live_scores, dtype=np.float64),
        face_match_threshold=pipeline.face_match_threshold,
        anti_spoof_threshold=pipeline.anti_spoof_threshold,
        skipped_no_face=skipped_no_face,
        skipped_other=skipped_other,
    )


def run_latency_benchmark(
    pipeline: BenchmarkPipeline,
    bundle: ManifestBundle,
    *,
    warmup_count: int,
    sample_count: int,
) -> LatencyReport | None:
    probes = bundle.probe_entries
    if not probes:
        return None

    reference = next(iter(bundle.references.values()))
    reference_path = entry_image_path(reference)
    reference_face = pipeline.extract(reference_path)
    if reference_face is None:
        logger.warning("Latency benchmark skipped — reference has no face")
        return None

    cycle = probes * max(1, (warmup_count + sample_count + len(probes) - 1) // len(probes))
    selected = cycle[: warmup_count + sample_count]

    totals: list[float] = []
    detect: list[float] = []
    anti_spoof: list[float] = []
    align: list[float] = []
    embed: list[float] = []
    match: list[float] = []

    for index, entry in enumerate(selected):
        timings = pipeline.timed_verify_stages(
            entry_image_path(entry),
            reference_face.embedding,
        )
        if timings is None:
            continue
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


def run_cfbd_benchmark(config: BenchmarkConfig | None = None) -> BenchmarkResult:
    if not is_dataset_available():
        raise RuntimeError(
            "CFBD not found — extract OSF archive to data/CFBD/ (Stimuli/) "
            "or set DATASET_CFBD_PATH"
        )

    cfg = config or BenchmarkConfig()
    manifest_path = resolve_manifest_path(cfg.manifest_path)
    bundle = _filter_manifest(load_manifest(manifest_path), cfg.max_identities)

    pipeline = load_benchmark_pipeline(
        face_match_threshold=cfg.face_match_threshold,
        anti_spoof_threshold=cfg.anti_spoof_threshold,
    )
    try:
        if cfg.skip_accuracy:
            thresholds = AccuracyThresholds(
                face_match_threshold=pipeline.face_match_threshold,
                anti_spoof_threshold=pipeline.anti_spoof_threshold,
            )
            accuracy = AccuracyReport(
                genuine_scores=np.array([], dtype=np.float64),
                impostor_scores=np.array([], dtype=np.float64),
                live_scores=np.array([], dtype=np.float64),
                face_match_threshold=pipeline.face_match_threshold,
                anti_spoof_threshold=pipeline.anti_spoof_threshold,
                skipped_no_face=0,
                skipped_other=0,
            )
            gates = {"far": True, "eer": True, "bpcer": True}
        else:
            accuracy = run_accuracy_benchmark(pipeline, bundle)
            thresholds = AccuracyThresholds(
                face_match_threshold=accuracy.face_match_threshold,
                anti_spoof_threshold=accuracy.anti_spoof_threshold,
            )
            gates = accuracy.gate_results(thresholds)

        latency = None
        if not cfg.skip_latency:
            latency = run_latency_benchmark(
                pipeline,
                bundle,
                warmup_count=cfg.latency_warmup,
                sample_count=cfg.latency_samples,
            )
    finally:
        shutdown_benchmark_pipeline()

    return BenchmarkResult(
        dataset="CFBD",
        manifest_path=str(manifest_path),
        model_count=len(bundle.identities),
        probe_count=len(bundle.probe_entries),
        accuracy=accuracy,
        latency=latency,
        gates=gates,
        thresholds=thresholds,
    )


def format_benchmark_report(result: BenchmarkResult) -> str:
    accuracy = result.accuracy
    eer_value, eer_threshold = accuracy.eer()
    lines = [
        "=== CFBD benchmark (accuracy + latency) ===",
        f"Manifest : {result.manifest_path}",
        f"Models   : {result.model_count}",
        f"Probes   : {result.probe_count}",
    ]
    if accuracy.genuine_count == 0 and accuracy.impostor_count == 0:
        lines.extend(
            [
                "",
                "--- Accuracy ---",
                "(skipped — latency-only run)",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "--- Accuracy ---",
                f"FACE_MATCH_THRESHOLD   : {accuracy.face_match_threshold:.4f}",
                f"ANTI_SPOOF_THRESHOLD   : {accuracy.anti_spoof_threshold:.4f}",
                f"Genuine pairs          : {accuracy.genuine_count}",
                f"Impostor pairs         : {accuracy.impostor_count}",
                f"Live anti-spoof trials : {accuracy.live_count}",
                f"Skipped (no face)      : {accuracy.skipped_no_face}",
                f"Skipped (other)        : {accuracy.skipped_other}",
                "",
                f"FAR @ match threshold  : {accuracy.far_at():.4%} ({int(round(accuracy.far_at() * accuracy.impostor_count))}/{accuracy.impostor_count})",
                f"FRR @ match threshold  : {accuracy.frr_at():.4%} ({int(round(accuracy.frr_at() * accuracy.genuine_count))}/{accuracy.genuine_count})",
                f"EER                    : {eer_value:.4%} (τ={eer_threshold:.4f})",
                f"BPCER @ spoof threshold: {accuracy.bpcer_at():.4%} ({int(round(accuracy.bpcer_at() * accuracy.live_count))}/{accuracy.live_count})",
                "",
                "--- Gates (docs/TESTING.md §4.2) ---",
                f"FAR  ≤ {result.thresholds.max_far:.2%} : {'PASS' if result.gates['far'] else 'FAIL'}",
                f"EER  ≤ {result.thresholds.max_eer:.2%} : {'PASS' if result.gates['eer'] else 'FAIL'}",
                f"BPCER ≤ {result.thresholds.max_bpcer:.2%} : {'PASS' if result.gates['bpcer'] else 'FAIL'}",
            ]
        )

    if result.latency is not None:
        latency = result.latency
        total = latency.summary_ms(latency.total_ms)
        lines.extend(
            [
                "",
                "--- Latency (CPU, post-warmup) ---",
                f"Warmup requests : {latency.warmup_count}",
                f"Measured samples: {latency.sample_count}",
                f"Total ms        : mean={total['mean']:.1f} p50={total['p50']:.1f} p95={total['p95']:.1f}",
            ]
        )
        for label, values in (
            ("Detect", latency.detect_ms),
            ("Anti-spoof", latency.anti_spoof_ms),
            ("Align", latency.align_ms),
            ("Embed", latency.embed_ms),
            ("Match", latency.match_ms),
        ):
            summary = latency.summary_ms(values)
            lines.append(
                f"{label:<12}: mean={summary['mean']:.1f} p50={summary['p50']:.1f} p95={summary['p95']:.1f}"
            )

    return "\n".join(lines)


def write_benchmark_json(result: BenchmarkResult, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result.to_dict(), handle, indent=2)
        handle.write("\n")
