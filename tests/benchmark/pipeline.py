"""Load inference stack once for CFBD benchmark runs."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.core.anti_spoof_loader import (
    load_anti_spoof_model,
    shutdown_anti_spoof_model,
    warmup_anti_spoof_model,
)
from app.core.config import Settings, get_settings
from app.core.insightface_embedder_loader import (
    load_insightface_embedder,
    shutdown_insightface_embedder,
    warmup_insightface_embedder,
)
from app.core.insightface_loader import (
    load_insightface_detect,
    shutdown_insightface,
    warmup_insightface_detect,
)
from app.services.anti_spoofing import AntiSpoofing
from app.services.face_alignment import FaceAlignment
from app.services.face_detector import FaceDetector, NoFaceDetectedError
from app.services.face_embedding import FaceEmbedding
from app.services.face_matching_service import FaceMatchingService
from tests.datasets.cfbd import load_rgb_image


@dataclass
class ExtractedFace:
    embedding: np.ndarray
    live_score: float


@dataclass
class BenchmarkPipeline:
    detector: FaceDetector
    anti_spoof: AntiSpoofing
    alignment: FaceAlignment
    embedding: FaceEmbedding
    matching: FaceMatchingService
    face_match_threshold: float
    anti_spoof_threshold: float

    def extract(self, image_path: Path) -> ExtractedFace | None:
        image = load_rgb_image(image_path)
        try:
            face = self.detector.detect_largest(image)
        except NoFaceDetectedError:
            return None

        live_score = self.anti_spoof.score_face(image, face)
        aligned = self.alignment.align_face(image, face)
        vector = self.embedding.embed(aligned)
        return ExtractedFace(embedding=vector, live_score=live_score)

    def timed_verify_stages(
        self,
        image_path: Path,
        reference_embedding: np.ndarray,
    ) -> dict[str, float] | None:
        image = load_rgb_image(image_path)
        timings: dict[str, float] = {}

        started = time.perf_counter()
        try:
            face = self.detector.detect_largest(image)
        except NoFaceDetectedError:
            return None
        timings["detect_ms"] = (time.perf_counter() - started) * 1000.0

        started = time.perf_counter()
        live_score = self.anti_spoof.score_face(image, face)
        timings["anti_spoof_ms"] = (time.perf_counter() - started) * 1000.0
        if live_score < self.anti_spoof_threshold:
            timings["align_ms"] = 0.0
            timings["embed_ms"] = 0.0
            timings["match_ms"] = 0.0
            timings["total_ms"] = sum(timings.values())
            return timings

        started = time.perf_counter()
        aligned = self.alignment.align_face(image, face)
        timings["align_ms"] = (time.perf_counter() - started) * 1000.0

        started = time.perf_counter()
        probe = self.embedding.embed(aligned)
        timings["embed_ms"] = (time.perf_counter() - started) * 1000.0

        started = time.perf_counter()
        self.matching.match(probe, reference_embedding)
        timings["match_ms"] = (time.perf_counter() - started) * 1000.0
        timings["total_ms"] = sum(timings.values())
        return timings


def load_benchmark_pipeline(
    settings: Settings | None = None,
    *,
    face_match_threshold: float | None = None,
    anti_spoof_threshold: float | None = None,
) -> BenchmarkPipeline:
    resolved = settings or get_settings()
    shutdown_insightface()
    shutdown_insightface_embedder()
    shutdown_anti_spoof_model()

    insightface_app = load_insightface_detect(resolved)
    if insightface_app is None:
        raise RuntimeError("InsightFace detect not loaded — run: python scripts/fetch_models.py")
    warmup_insightface_detect(insightface_app)

    embedder = load_insightface_embedder(resolved)
    if embedder is None:
        shutdown_insightface()
        raise RuntimeError("InsightFace embedder not loaded — run: python scripts/fetch_models.py")
    warmup_insightface_embedder(embedder)

    anti_spoof_model = load_anti_spoof_model(resolved)
    if anti_spoof_model is None:
        shutdown_insightface()
        shutdown_insightface_embedder()
        raise RuntimeError("MiniFASNetV2 not loaded — run: python scripts/fetch_models.py")
    warmup_anti_spoof_model(anti_spoof_model)

    match_threshold = (
        face_match_threshold
        if face_match_threshold is not None
        else resolved.face_match_threshold
    )
    spoof_threshold = (
        anti_spoof_threshold
        if anti_spoof_threshold is not None
        else resolved.anti_spoof_threshold
    )

    return BenchmarkPipeline(
        detector=FaceDetector(insightface_app=insightface_app),
        anti_spoof=AntiSpoofing(model=anti_spoof_model),
        alignment=FaceAlignment(),
        embedding=FaceEmbedding(embedder=embedder),
        matching=FaceMatchingService(threshold=match_threshold),
        face_match_threshold=match_threshold,
        anti_spoof_threshold=spoof_threshold,
    )


def shutdown_benchmark_pipeline() -> None:
    shutdown_insightface()
    shutdown_insightface_embedder()
    shutdown_anti_spoof_model()
