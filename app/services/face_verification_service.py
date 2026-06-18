"""Verify orchestrator — detect → anti-spoof → align → embed → match (PLAN Phase 7)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.db.repository import DriverRepository
from app.services.anti_spoofing import AntiSpoofing, AntiSpoofingNotLoadedError
from app.services.face_alignment import AlignmentFailedError, FaceAlignment
from app.services.face_detector import (
    FaceDetection,
    FaceDetector,
    FaceDetectorNotLoadedError,
    NoFaceDetectedError,
)
from app.services.face_embedding import (
    EmbeddingFailedError,
    FaceEmbedding,
    FaceEmbeddingNotLoadedError,
)
from app.services.face_matching_service import FaceMatchingService
from app.utils.response import verify_failure_data

logger = logging.getLogger(__name__)

_MOCK_VERIFIED_LIVE_SCORE = 0.93
_MOCK_VERIFIED_SIMILARITY_SCORE = 0.71


@dataclass(frozen=True)
class VerifyOutcome:
    """Result of the verify pipeline (API + audit)."""

    success: bool
    data: dict[str, Any]
    error: dict[str, str] | None
    processing_time_ms: int | None = None


class FaceVerificationService:
    """Orchestrator: pre-check → detect → anti-spoof → align → embed → match."""

    def __init__(
        self,
        face_detector: FaceDetector | None = None,
        anti_spoofing: AntiSpoofing | None = None,
        face_alignment: FaceAlignment | None = None,
        face_embedding: FaceEmbedding | None = None,
        face_matching: FaceMatchingService | None = None,
        *,
        anti_spoof_threshold: float | None = None,
    ) -> None:
        settings = get_settings()
        self._detector = face_detector if face_detector is not None else FaceDetector()
        self._anti_spoof = anti_spoofing if anti_spoofing is not None else AntiSpoofing()
        self._alignment = face_alignment if face_alignment is not None else FaceAlignment()
        self._embedding = face_embedding if face_embedding is not None else FaceEmbedding()
        self._matching = face_matching if face_matching is not None else FaceMatchingService()
        self._anti_spoof_threshold = (
            anti_spoof_threshold
            if anti_spoof_threshold is not None
            else settings.anti_spoof_threshold
        )

    def verify(
        self,
        *,
        driver_id: str,
        image_rgb: np.ndarray,
        driver_repository: DriverRepository,
    ) -> VerifyOutcome:
        """Run full verify pipeline including reference load and face matching."""
        started = time.perf_counter()

        if not driver_repository.exists(driver_id):
            logger.info("Verify pre-check: driver not found driver_id=%s", driver_id)
            return VerifyOutcome(
                success=False,
                data=verify_failure_data(driver_id=driver_id),
                error={"code": "DRIVER_NOT_FOUND", "message": "Driver not found"},
                processing_time_ms=0,
            )

        try:
            face = self._detector.detect_largest(image_rgb)
        except FaceDetectorNotLoadedError:
            logger.warning(
                "InsightFace not loaded — verify pipeline cannot detect for driver_id=%s",
                driver_id,
            )
            return self._failure_outcome(
                driver_id,
                code="NO_FACE_DETECTED",
                message="No face detected",
                processing_time_ms=0,
            )
        except NoFaceDetectedError:
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Verify: no face for driver_id=%s", driver_id)
            return self._failure_outcome(
                driver_id,
                code="NO_FACE_DETECTED",
                message="No face detected",
                processing_time_ms=elapsed_ms,
            )

        live_score = self._score_antispoof(image_rgb, face)
        if live_score is not None and live_score < self._anti_spoof_threshold:
            elapsed_ms = self._elapsed_ms(started)
            logger.info(
                "Verify: spoof detected for driver_id=%s (live_score=%.4f)",
                driver_id,
                live_score,
            )
            return self._failure_outcome(
                driver_id,
                code="SPOOF_DETECTED",
                message="Spoof detected",
                processing_time_ms=elapsed_ms,
                live_score=live_score,
            )

        try:
            aligned = self._alignment.align_face(image_rgb, face)
        except AlignmentFailedError:
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Verify: alignment failed for driver_id=%s", driver_id)
            return self._failure_outcome(
                driver_id,
                code="ALIGNMENT_FAILED",
                message="Face alignment failed",
                processing_time_ms=elapsed_ms,
                live_score=live_score,
            )

        try:
            probe = self._embedding.embed(aligned)
        except (EmbeddingFailedError, FaceEmbeddingNotLoadedError):
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Verify: embedding failed for driver_id=%s", driver_id)
            return self._failure_outcome(
                driver_id,
                code="EMBEDDING_FAILED",
                message="Face embedding failed",
                processing_time_ms=elapsed_ms,
                live_score=live_score,
            )

        reference = driver_repository.get_reference_embedding(driver_id)
        if reference is None:
            elapsed_ms = self._elapsed_ms(started)
            logger.warning(
                "Verify: missing reference embedding for driver_id=%s after exists check",
                driver_id,
            )
            return self._failure_outcome(
                driver_id,
                code="DRIVER_NOT_FOUND",
                message="Driver not found",
                processing_time_ms=elapsed_ms,
                live_score=live_score,
            )

        match = self._matching.match(probe, reference)
        elapsed_ms = self._elapsed_ms(started)
        logger.info(
            "Verify: match complete for driver_id=%s (result=%s, similarity=%.4f)",
            driver_id,
            match.final_result,
            match.similarity_score,
        )
        return VerifyOutcome(
            success=True,
            data={
                "driver_id": driver_id,
                "final_result": match.final_result,
                "live_score": live_score,
                "similarity_score": match.similarity_score,
            },
            error=None,
            processing_time_ms=elapsed_ms,
        )

    def run_detect_phase(self, *, driver_id: str, image_rgb: np.ndarray) -> VerifyOutcome:
        """Legacy stub for POST /verify until Phase 7.3 wires ``verify()``."""
        started = time.perf_counter()

        try:
            face = self._detector.detect_largest(image_rgb)
        except FaceDetectorNotLoadedError:
            logger.warning(
                "InsightFace not loaded — verify stub skipping detect for driver_id=%s",
                driver_id,
            )
            return self._mock_verified_outcome(driver_id, processing_time_ms=0)
        except NoFaceDetectedError:
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Verify: no face for driver_id=%s", driver_id)
            return VerifyOutcome(
                success=False,
                data=verify_failure_data(driver_id=driver_id),
                error={"code": "NO_FACE_DETECTED", "message": "No face detected"},
                processing_time_ms=elapsed_ms,
            )

        live_score = self._score_antispoof(image_rgb, face)
        elapsed_ms = self._elapsed_ms(started)

        if live_score is not None and live_score < self._anti_spoof_threshold:
            logger.info(
                "Verify: spoof detected for driver_id=%s (live_score=%.4f)",
                driver_id,
                live_score,
            )
            return VerifyOutcome(
                success=False,
                data=verify_failure_data(driver_id=driver_id, live_score=live_score),
                error={"code": "SPOOF_DETECTED", "message": "Spoof detected"},
                processing_time_ms=elapsed_ms,
            )

        return self._continue_pipeline(
            driver_id,
            live_score=live_score,
            processing_time_ms=elapsed_ms,
        )

    def _score_antispoof(self, image_rgb: np.ndarray, face: FaceDetection) -> float | None:
        """Return live_score, or None when anti-spoof model is unavailable."""
        try:
            return self._anti_spoof.score_face(image_rgb, face)
        except AntiSpoofingNotLoadedError:
            logger.warning("MiniFASNetV2 not loaded — skipping anti-spoof gate in verify")
            return None

    def _continue_pipeline(
        self,
        driver_id: str,
        *,
        live_score: float | None,
        processing_time_ms: int,
    ) -> VerifyOutcome:
        """Mock post anti-spoof steps (removed when API uses ``verify()`` in 7.3)."""
        resolved_live_score = live_score if live_score is not None else _MOCK_VERIFIED_LIVE_SCORE
        logger.info(
            "Verify: anti-spoof passed for driver_id=%s (live_score=%.4f, mock verified)",
            driver_id,
            resolved_live_score,
        )
        return VerifyOutcome(
            success=True,
            data={
                "driver_id": driver_id,
                "final_result": "verified",
                "live_score": resolved_live_score,
                "similarity_score": _MOCK_VERIFIED_SIMILARITY_SCORE,
            },
            error=None,
            processing_time_ms=processing_time_ms,
        )

    @staticmethod
    def _failure_outcome(
        driver_id: str,
        *,
        code: str,
        message: str,
        processing_time_ms: int,
        live_score: float | None = None,
    ) -> VerifyOutcome:
        return VerifyOutcome(
            success=False,
            data=verify_failure_data(driver_id=driver_id, live_score=live_score),
            error={"code": code, "message": message},
            processing_time_ms=processing_time_ms,
        )

    @staticmethod
    def _mock_verified_outcome(driver_id: str, *, processing_time_ms: int) -> VerifyOutcome:
        return VerifyOutcome(
            success=True,
            data={
                "driver_id": driver_id,
                "final_result": "verified",
                "live_score": _MOCK_VERIFIED_LIVE_SCORE,
                "similarity_score": _MOCK_VERIFIED_SIMILARITY_SCORE,
            },
            error=None,
            processing_time_ms=processing_time_ms,
        )

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))
