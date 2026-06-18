"""Unit tests for FaceEmbedding service (Phase 5 — 5.3)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.face_alignment import DEFAULT_ALIGNED_SIZE
from app.services.face_embedding import (
    EmbeddingFailedError,
    FaceEmbedding,
    FaceEmbeddingNotLoadedError,
)


def _aligned_face(*, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 255, (DEFAULT_ALIGNED_SIZE, DEFAULT_ALIGNED_SIZE, 3), dtype=np.uint8)


def _mock_embedder(*, raw: np.ndarray | None = None) -> MagicMock:
    model = MagicMock()
    if raw is None:
        rng = np.random.default_rng(7)
        raw = rng.standard_normal(EMBEDDING_DIM).astype(np.float32)
    model.get_feat.return_value = raw.reshape(1, -1)
    return model


def test_embed_returns_512_dim_l2_normalized_vector() -> None:
    raw = np.arange(EMBEDDING_DIM, dtype=np.float32) + 1.0
    service = FaceEmbedding(embedder=_mock_embedder(raw=raw))

    embedding = service.embed(_aligned_face())

    assert embedding.shape == (EMBEDDING_DIM,)
    assert embedding.dtype == np.float32
    assert np.isclose(float(np.linalg.norm(embedding)), 1.0, atol=1e-6)


def test_embed_normalizes_known_vector() -> None:
    raw = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    raw[0] = 3.0
    raw[1] = 4.0
    service = FaceEmbedding(embedder=_mock_embedder(raw=raw))

    embedding = service.embed(_aligned_face())

    assert np.isclose(embedding[0], 0.6, atol=1e-6)
    assert np.isclose(embedding[1], 0.8, atol=1e-6)
    assert np.isclose(float(np.linalg.norm(embedding)), 1.0, atol=1e-6)


def test_embed_raises_when_embedder_not_loaded() -> None:
    with patch("app.services.face_embedding.get_insightface_embedder", return_value=None):
        service = FaceEmbedding()
        with pytest.raises(FaceEmbeddingNotLoadedError, match="not loaded"):
            service.embed(_aligned_face())


def test_embed_raises_on_zero_norm_output() -> None:
    service = FaceEmbedding(embedder=_mock_embedder(raw=np.zeros(EMBEDDING_DIM, dtype=np.float32)))

    with pytest.raises(EmbeddingFailedError, match="zero or non-finite"):
        service.embed(_aligned_face())


def test_embed_raises_on_wrong_output_dimension() -> None:
    service = FaceEmbedding(embedder=_mock_embedder(raw=np.ones(128, dtype=np.float32)))

    with pytest.raises(EmbeddingFailedError, match="expected embedding dimension"):
        service.embed(_aligned_face())


def test_embed_raises_when_inference_fails() -> None:
    model = MagicMock()
    model.get_feat.side_effect = RuntimeError("onnx failed")
    service = FaceEmbedding(embedder=model)

    with pytest.raises(EmbeddingFailedError, match="Face embedding failed"):
        service.embed(_aligned_face())


@pytest.mark.parametrize(
    "bad_face",
    [
        np.zeros((64, 64, 3), dtype=np.uint8),
        np.zeros((112, 112, 3), dtype=np.float32),
        "not-an-array",
    ],
)
def test_embed_rejects_invalid_aligned_face(bad_face: object) -> None:
    service = FaceEmbedding(embedder=_mock_embedder())

    with pytest.raises((TypeError, ValueError)):
        service.embed(bad_face)  # type: ignore[arg-type]
