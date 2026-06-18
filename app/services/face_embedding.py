"""ArcFace embedding from aligned face patches (PLAN Phase 5 — 5.3)."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from app.core.insightface_embedder_loader import EMBEDDING_DIM, get_insightface_embedder
from app.services.face_alignment import DEFAULT_ALIGNED_SIZE

logger = logging.getLogger(__name__)


class FaceEmbeddingNotLoadedError(RuntimeError):
    """Raised when embed is called but ArcFace was not loaded at startup."""


class EmbeddingFailedError(Exception):
    """Raised when the recognition model cannot produce a valid embedding."""

    code: str = "EMBEDDING_FAILED"

    def __init__(self, message: str = "Face embedding failed") -> None:
        super().__init__(message)


class FaceEmbedding:
    """Extract L2-normalized 512-D embedding from an aligned RGB face patch."""

    def __init__(
        self,
        embedder: Any | None = None,
        *,
        expected_size: int = DEFAULT_ALIGNED_SIZE,
    ) -> None:
        self._embedder = embedder if embedder is not None else get_insightface_embedder()
        self._expected_size = expected_size

    def embed(self, aligned_face: np.ndarray) -> np.ndarray:
        """Return L2-normalized embedding vector with shape ``(512,)``."""
        if self._embedder is None:
            raise FaceEmbeddingNotLoadedError(
                "InsightFace embedder is not loaded — check INSIGHTFACE_BUFFALO_L_PATH"
            )
        self._validate_aligned_face(aligned_face)

        try:
            raw = self._embedder.get_feat(aligned_face)
        except Exception as exc:
            logger.warning("Face embedding inference failed: %s", exc)
            raise EmbeddingFailedError() from exc

        vector = np.asarray(raw, dtype=np.float32).reshape(-1)
        if vector.shape != (EMBEDDING_DIM,):
            raise EmbeddingFailedError(
                f"expected embedding dimension {EMBEDDING_DIM}, got {vector.shape[0]}"
            )

        return self._l2_normalize(vector)

    @staticmethod
    def _l2_normalize(vector: np.ndarray) -> np.ndarray:
        norm = float(np.linalg.norm(vector))
        if norm == 0.0 or not np.isfinite(norm):
            raise EmbeddingFailedError("embedding norm is zero or non-finite")
        return (vector / norm).astype(np.float32)

    def _validate_aligned_face(self, aligned_face: np.ndarray) -> None:
        if not isinstance(aligned_face, np.ndarray):
            raise TypeError("aligned_face must be a numpy.ndarray")
        if aligned_face.dtype != np.uint8:
            raise ValueError("aligned_face must have dtype uint8")
        expected_shape = (self._expected_size, self._expected_size, 3)
        if aligned_face.shape != expected_shape:
            raise ValueError(
                f"aligned_face must have shape {expected_shape}, got {aligned_face.shape}"
            )
