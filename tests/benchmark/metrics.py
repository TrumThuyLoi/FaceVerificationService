"""Biometric metric helpers for CFBD benchmark reports."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class AccuracyThresholds:
    face_match_threshold: float = 0.25
    anti_spoof_threshold: float = 0.3
    max_far: float = 0.01
    max_eer: float = 0.05
    max_bpcer: float = 0.10


@dataclass(frozen=True)
class AccuracyReport:
    genuine_scores: np.ndarray
    impostor_scores: np.ndarray
    live_scores: np.ndarray
    face_match_threshold: float
    anti_spoof_threshold: float
    skipped_no_face: int
    skipped_other: int

    @property
    def genuine_count(self) -> int:
        return int(self.genuine_scores.size)

    @property
    def impostor_count(self) -> int:
        return int(self.impostor_scores.size)

    @property
    def live_count(self) -> int:
        return int(self.live_scores.size)

    def far_at(self, threshold: float | None = None) -> float:
        t = self.face_match_threshold if threshold is None else threshold
        if self.impostor_count == 0:
            return float("nan")
        return float(np.mean(self.impostor_scores >= t))

    def frr_at(self, threshold: float | None = None) -> float:
        t = self.face_match_threshold if threshold is None else threshold
        if self.genuine_count == 0:
            return float("nan")
        return float(np.mean(self.genuine_scores < t))

    def bpcer_at(self, threshold: float | None = None) -> float:
        t = self.anti_spoof_threshold if threshold is None else threshold
        if self.live_count == 0:
            return float("nan")
        return float(np.mean(self.live_scores < t))

    def eer(self) -> tuple[float, float]:
        """Return (EER, threshold_at_eer)."""
        if self.genuine_count == 0 or self.impostor_count == 0:
            return float("nan"), float("nan")

        thresholds = np.unique(
            np.concatenate([self.genuine_scores, self.impostor_scores])
        )
        best_diff = float("inf")
        best_eer = 1.0
        best_threshold = float(thresholds[0])

        for threshold in thresholds:
            far = float(np.mean(self.impostor_scores >= threshold))
            frr = float(np.mean(self.genuine_scores < threshold))
            diff = abs(far - frr)
            if diff < best_diff:
                best_diff = diff
                best_eer = (far + frr) / 2.0
                best_threshold = float(threshold)

        return best_eer, best_threshold

    def gate_results(self, thresholds: AccuracyThresholds | None = None) -> dict[str, bool]:
        gates = thresholds or AccuracyThresholds(
            face_match_threshold=self.face_match_threshold,
            anti_spoof_threshold=self.anti_spoof_threshold,
        )
        eer_value, _ = self.eer()
        return {
            "far": self.far_at(gates.face_match_threshold) <= gates.max_far,
            "eer": eer_value <= gates.max_eer,
            "bpcer": self.bpcer_at(gates.anti_spoof_threshold) <= gates.max_bpcer,
        }


@dataclass(frozen=True)
class LatencyReport:
    warmup_count: int
    sample_count: int
    total_ms: np.ndarray
    detect_ms: np.ndarray
    anti_spoof_ms: np.ndarray
    align_ms: np.ndarray
    embed_ms: np.ndarray
    match_ms: np.ndarray

    def summary_ms(self, values: np.ndarray) -> dict[str, float]:
        if values.size == 0:
            return {"mean": float("nan"), "p50": float("nan"), "p95": float("nan")}
        return {
            "mean": float(np.mean(values)),
            "p50": float(np.percentile(values, 50)),
            "p95": float(np.percentile(values, 95)),
        }
