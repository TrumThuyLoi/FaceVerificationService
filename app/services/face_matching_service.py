"""Cosine similarity matching for verify pipeline (PLAN Phase 7 — 7.1)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from app.core.config import get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM

logger = logging.getLogger(__name__)

_DEFAULT_FACE_MATCH_THRESHOLD = 0.25


@dataclass(frozen=True)
class MatchOutcome:
    """Result of comparing probe vs reference embeddings."""

    final_result: str
    similarity_score: float


class FaceMatchingService:
    """Compare L2-normalized embeddings via cosine similarity + threshold."""

    def __init__(self, *, threshold: float | None = None) -> None:
        self._threshold = (
            threshold
            if threshold is not None
            else get_settings().face_match_threshold
        )

    def match(
        self,
        probe_embedding: np.ndarray | list[float],
        reference_embedding: np.ndarray | list[float],
    ) -> MatchOutcome:
        """Return ``verified`` or ``not_match`` with cosine similarity score."""
        similarity = self.cosine_similarity(probe_embedding, reference_embedding)
        final_result = "verified" if similarity >= self._threshold else "not_match"
        logger.debug(
            "Face match similarity=%.4f threshold=%.4f → %s",
            similarity,
            self._threshold,
            final_result,
        )
        return MatchOutcome(final_result=final_result, similarity_score=similarity)

    @staticmethod
    def cosine_similarity(
        left: np.ndarray | list[float],
        right: np.ndarray | list[float],
    ) -> float:
        """Cosine similarity for equal-length vectors (L2-normalized embeddings)."""
        a = np.asarray(left, dtype=np.float32).reshape(-1)
        b = np.asarray(right, dtype=np.float32).reshape(-1)
        if a.shape != (EMBEDDING_DIM,) or b.shape != (EMBEDDING_DIM,):
            raise ValueError(
                f"embeddings must have dimension {EMBEDDING_DIM}, "
                f"got {a.shape[0]} and {b.shape[0]}"
            )

        norm_a = float(np.linalg.norm(a))
        norm_b = float(np.linalg.norm(b))
        if norm_a == 0.0 or norm_b == 0.0 or not np.isfinite(norm_a) or not np.isfinite(norm_b):
            raise ValueError("embedding norm is zero or non-finite")

        return float(np.dot(a / norm_a, b / norm_b))
