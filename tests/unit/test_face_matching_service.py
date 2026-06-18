"""Unit tests for FaceMatchingService (Phase 7 — 7.1)."""

from __future__ import annotations

import numpy as np
import pytest

from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.face_matching_service import FaceMatchingService

THRESHOLD = 0.25


def _unit_vector(index: int, *, scale: float = 1.0) -> np.ndarray:
    vector = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    vector[index] = scale
    return vector


def test_cosine_similarity_identical_unit_vectors() -> None:
    left = _unit_vector(0)
    right = _unit_vector(0)

    assert FaceMatchingService.cosine_similarity(left, right) == pytest.approx(1.0)


def test_cosine_similarity_orthogonal_vectors() -> None:
    left = _unit_vector(0)
    right = _unit_vector(1)

    assert FaceMatchingService.cosine_similarity(left, right) == pytest.approx(0.0)


def test_match_same_identity_returns_verified() -> None:
    reference = _unit_vector(0)
    probe = _unit_vector(0)

    outcome = FaceMatchingService(threshold=THRESHOLD).match(probe, reference)

    assert outcome.final_result == "verified"
    assert outcome.similarity_score == pytest.approx(1.0)


def test_match_different_identity_returns_not_match() -> None:
    reference = _unit_vector(0)
    probe = _unit_vector(1)

    outcome = FaceMatchingService(threshold=THRESHOLD).match(probe, reference)

    assert outcome.final_result == "not_match"
    assert outcome.similarity_score == pytest.approx(0.0)


def test_match_at_threshold_boundary() -> None:
    reference = _unit_vector(0)
    probe = (0.5 * _unit_vector(0) + 0.5 * _unit_vector(1)).astype(np.float32)
    probe /= np.linalg.norm(probe)
    similarity = FaceMatchingService.cosine_similarity(probe, reference)

    at_threshold = FaceMatchingService(threshold=similarity).match(probe, reference)
    below_threshold = FaceMatchingService(threshold=similarity + 1e-6).match(probe, reference)

    assert at_threshold.final_result == "verified"
    assert below_threshold.final_result == "not_match"
    assert at_threshold.similarity_score == pytest.approx(similarity)


def test_match_accepts_python_lists() -> None:
    reference = _unit_vector(2).tolist()
    probe = _unit_vector(2).tolist()

    outcome = FaceMatchingService(threshold=THRESHOLD).match(probe, reference)

    assert outcome.final_result == "verified"


def test_cosine_similarity_rejects_wrong_dimension() -> None:
    with pytest.raises(ValueError, match=str(EMBEDDING_DIM)):
        FaceMatchingService.cosine_similarity([1.0, 0.0], _unit_vector(0))


def test_cosine_similarity_rejects_zero_vector() -> None:
    with pytest.raises(ValueError, match="zero or non-finite"):
        FaceMatchingService.cosine_similarity(np.zeros(EMBEDDING_DIM), _unit_vector(0))
