"""Integration tests for FaceEmbedding stability on CFBD fixtures (Phase 5 — 5.4)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.core.config import get_settings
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
from app.services.face_alignment import FaceAlignment
from app.services.face_detector import FaceDetector
from app.services.face_embedding import FaceEmbedding
from tests.datasets.cfbd import (
    first_identity_with_min_images,
    first_two_distinct_identities,
    is_dataset_available,
    load_rgb_image,
)

pytestmark = [pytest.mark.integration, pytest.mark.dataset]

# Default go-live threshold — see docs/MODELS.md §4.2, .env.example
DEFAULT_FACE_MATCH_THRESHOLD = 0.25


def cosine_similarity(left: np.ndarray, right: np.ndarray) -> float:
    """Cosine similarity for L2-normalized embedding vectors."""
    return float(np.dot(left, right))


@pytest.fixture(scope="module")
def require_cfbd_and_models() -> None:
    if not is_dataset_available():
        pytest.skip(
            "CFBD not found — download from https://osf.io/nb963/overview "
            "and extract to data/CFBD/ or set DATASET_CFBD_PATH"
        )

    shutdown_insightface()
    shutdown_insightface_embedder()
    settings = get_settings()

    insightface_app = load_insightface_detect(settings)
    if insightface_app is None:
        pytest.skip(
            "InsightFace buffalo_l not available — run: python scripts/fetch_models.py"
        )
    warmup_insightface_detect(insightface_app)

    embedder = load_insightface_embedder(settings)
    if embedder is None:
        shutdown_insightface()
        pytest.skip(
            "InsightFace embedder not available — run: python scripts/fetch_models.py"
        )
    warmup_insightface_embedder(embedder)


@pytest.fixture
def embedding_pipeline(require_cfbd_and_models: None) -> tuple[FaceDetector, FaceAlignment, FaceEmbedding]:
    return FaceDetector(), FaceAlignment(), FaceEmbedding()


def _embed_image(
    pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
    image_path: Path,
) -> np.ndarray:
    detector, alignment, embedding = pipeline
    image = load_rgb_image(image_path)
    face = detector.detect_largest(image)
    aligned = alignment.align_face(image, face)
    vector = embedding.embed(aligned)
    assert vector.shape == (512,)
    assert np.isclose(float(np.linalg.norm(vector)), 1.0, atol=1e-5)
    return vector


def test_v01_same_identity_embeddings_similar(
    embedding_pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
) -> None:
    """V-01 basic: two images of the same CFBD identity → high cosine similarity."""
    pair = first_identity_with_min_images(min_count=2)
    assert pair is not None, "Expected at least one CFBD identity with two images"

    _identity_key, image_paths = pair
    reference = _embed_image(embedding_pipeline, image_paths[0])
    probe = _embed_image(embedding_pipeline, image_paths[1])

    similarity = cosine_similarity(reference, probe)

    assert similarity >= DEFAULT_FACE_MATCH_THRESHOLD


def test_v02_different_identity_embeddings_dissimilar(
    embedding_pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
) -> None:
    """V-02 basic: two different CFBD identities → similarity below match threshold."""
    pair = first_two_distinct_identities(min_images_each=1)
    assert pair is not None, "Expected at least two CFBD identities with images"

    (identity_a, path_a), (identity_b, path_b) = pair
    assert identity_a != identity_b

    embedding_a = _embed_image(embedding_pipeline, path_a)
    embedding_b = _embed_image(embedding_pipeline, path_b)

    similarity = cosine_similarity(embedding_a, embedding_b)

    assert similarity < DEFAULT_FACE_MATCH_THRESHOLD
