"""Register orchestrator — detect → anti-spoof → align → embed (PLAN Phase 6 — 6.3)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.core.insightface_embedder_loader import EMBEDDING_DIM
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
from app.db.repository import DriverRepository
from app.services.image_storage_service import (
    ImageStorageService,
    build_driver_reference_object_key,
)
from app.utils.response import register_failure_data

logger = logging.getLogger(__name__)

_DEFAULT_ANTI_SPOOF_THRESHOLD = 0.3


@dataclass(frozen=True)
class RegisterOutcome:
    """Result of the register AI pipeline (persist + audit wired in later phases)."""

    success: bool
    data: dict[str, Any]
    error: dict[str, str] | None
    processing_time_ms: int | None = None
    embedding: list[float] | None = None


class DriverRegistrationService:
    """Orchestrator: detect → anti-spoof → align → embed → sync persist (PLAN 6.3–6.4)."""

    def __init__(
        self,
        face_detector: FaceDetector | None = None,
        anti_spoofing: AntiSpoofing | None = None,
        face_alignment: FaceAlignment | None = None,
        face_embedding: FaceEmbedding | None = None,
        *,
        anti_spoof_threshold: float = _DEFAULT_ANTI_SPOOF_THRESHOLD,
    ) -> None:
        self._detector = face_detector if face_detector is not None else FaceDetector()
        self._anti_spoof = anti_spoofing if anti_spoofing is not None else AntiSpoofing()
        self._alignment = face_alignment if face_alignment is not None else FaceAlignment()
        self._embedding = face_embedding if face_embedding is not None else FaceEmbedding()
        self._anti_spoof_threshold = anti_spoof_threshold

    def register(
        self,
        *,
        driver_id: str,
        full_name: str,
        image_rgb: np.ndarray,
    ) -> RegisterOutcome:
        """Run register vision pipeline; early exit on AI error codes."""
        started = time.perf_counter()
        failure = register_failure_data(driver_id=driver_id, full_name=full_name)

        try:
            face = self._detector.detect_largest(image_rgb)
        except FaceDetectorNotLoadedError:
            logger.warning(
                "InsightFace not loaded — register pipeline cannot detect for driver_id=%s",
                driver_id,
            )
            return self._failure_outcome(
                failure,
                code="NO_FACE_DETECTED",
                message="No face detected",
                processing_time_ms=0,
            )
        except NoFaceDetectedError:
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Register: no face for driver_id=%s", driver_id)
            return self._failure_outcome(
                failure,
                code="NO_FACE_DETECTED",
                message="No face detected",
                processing_time_ms=elapsed_ms,
            )

        live_score = self._score_antispoof(image_rgb, face)
        if live_score is not None and live_score < self._anti_spoof_threshold:
            elapsed_ms = self._elapsed_ms(started)
            logger.info(
                "Register: spoof detected for driver_id=%s (live_score=%.4f)",
                driver_id,
                live_score,
            )
            return self._failure_outcome(
                failure,
                code="SPOOF_DETECTED",
                message="Spoof detected",
                processing_time_ms=elapsed_ms,
            )

        try:
            aligned = self._alignment.align_face(image_rgb, face)
        except AlignmentFailedError:
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Register: alignment failed for driver_id=%s", driver_id)
            return self._failure_outcome(
                failure,
                code="ALIGNMENT_FAILED",
                message="Face alignment failed",
                processing_time_ms=elapsed_ms,
            )

        try:
            vector = self._embedding.embed(aligned)
        except (EmbeddingFailedError, FaceEmbeddingNotLoadedError):
            elapsed_ms = self._elapsed_ms(started)
            logger.info("Register: embedding failed for driver_id=%s", driver_id)
            return self._failure_outcome(
                failure,
                code="EMBEDDING_FAILED",
                message="Face embedding failed",
                processing_time_ms=elapsed_ms,
            )

        elapsed_ms = self._elapsed_ms(started)
        embedding = vector.astype(np.float32).tolist()
        assert len(embedding) == EMBEDDING_DIM

        logger.info(
            "Register: pipeline complete for driver_id=%s (live_score=%s, dim=%d)",
            driver_id,
            f"{live_score:.4f}" if live_score is not None else "n/a",
            EMBEDDING_DIM,
        )
        return RegisterOutcome(
            success=True,
            data={
                "driver_id": driver_id,
                "full_name": full_name,
                "reference_image_path": build_driver_reference_object_key(driver_id),
            },
            error=None,
            processing_time_ms=elapsed_ms,
            embedding=embedding,
        )

    def persist_registration(
        self,
        outcome: RegisterOutcome,
        *,
        driver_repository: DriverRepository,
        image_storage: ImageStorageService,
        image_bytes: bytes,
        content_type: str = "image/jpeg",
    ) -> RegisterOutcome:
        """Upload reference image + insert drivers row before HTTP response (PLAN 6.4)."""
        if not outcome.success or outcome.embedding is None:
            return outcome

        driver_id = outcome.data["driver_id"]
        full_name = outcome.data["full_name"]
        failure = register_failure_data(driver_id=driver_id, full_name=full_name)

        try:
            reference_path = image_storage.upload_driver_reference_image(
                driver_id=driver_id,
                image_bytes=image_bytes,
                content_type=content_type,
            )
        except Exception:
            logger.exception("Register: MinIO upload failed for driver_id=%s", driver_id)
            return RegisterOutcome(
                success=False,
                data=failure,
                error={"code": "INTERNAL_ERROR", "message": "Internal error"},
                processing_time_ms=outcome.processing_time_ms,
                embedding=None,
            )

        try:
            driver_repository.create(
                driver_id=driver_id,
                full_name=full_name,
                reference_image_path=reference_path,
                reference_embedding=outcome.embedding,
            )
        except Exception:
            logger.exception("Register: DB create failed for driver_id=%s", driver_id)
            return RegisterOutcome(
                success=False,
                data=failure,
                error={"code": "DATABASE_ERROR", "message": "Database error"},
                processing_time_ms=outcome.processing_time_ms,
                embedding=None,
            )

        return RegisterOutcome(
            success=True,
            data={
                "driver_id": driver_id,
                "full_name": full_name,
                "reference_image_path": reference_path,
            },
            error=None,
            processing_time_ms=outcome.processing_time_ms,
            embedding=outcome.embedding,
        )

    def _score_antispoof(self, image_rgb: np.ndarray, face: FaceDetection) -> float | None:
        """Return live_score, or None when anti-spoof model is unavailable."""
        try:
            return self._anti_spoof.score_face(image_rgb, face)
        except AntiSpoofingNotLoadedError:
            logger.warning("MiniFASNetV2 not loaded — skipping anti-spoof gate in register")
            return None

    @staticmethod
    def _failure_outcome(
        data: dict[str, Any],
        *,
        code: str,
        message: str,
        processing_time_ms: int,
    ) -> RegisterOutcome:
        return RegisterOutcome(
            success=False,
            data=data,
            error={"code": code, "message": message},
            processing_time_ms=processing_time_ms,
        )

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))
