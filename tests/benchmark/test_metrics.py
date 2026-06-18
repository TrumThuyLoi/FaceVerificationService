"""Unit tests for benchmark metric helpers."""

from __future__ import annotations

import numpy as np

from tests.benchmark.metrics import AccuracyReport, AccuracyThresholds


def test_eer_perfect_separation() -> None:
    genuine = np.linspace(0.8, 1.0, 50)
    impostor = np.linspace(0.0, 0.2, 50)
    report = AccuracyReport(
        genuine_scores=genuine,
        impostor_scores=impostor,
        live_scores=np.ones(10),
        face_match_threshold=0.25,
        anti_spoof_threshold=0.3,
        skipped_no_face=0,
        skipped_other=0,
    )
    eer, _ = report.eer()
    assert eer < 0.01
    assert report.far_at(0.5) == 0.0
    assert report.frr_at(0.5) == 0.0


def test_gate_results_respects_thresholds() -> None:
    report = AccuracyReport(
        genuine_scores=np.array([0.9, 0.8, 0.7]),
        impostor_scores=np.array([0.05, 0.10, 0.15]),
        live_scores=np.array([0.9, 0.8, 0.85]),
        face_match_threshold=0.25,
        anti_spoof_threshold=0.3,
        skipped_no_face=0,
        skipped_other=0,
    )
    gates = report.gate_results(AccuracyThresholds())
    assert gates == {"far": True, "eer": True, "bpcer": True}
