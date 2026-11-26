"""Distribution-shift statistics for one pair of numeric samples."""

from __future__ import annotations

import numpy as np
from scipy import stats

from drift_service.service.constants import KS_LOW, KS_MEDIUM


def clean(values) -> np.ndarray:
    array = np.asarray(values, dtype=float).ravel()
    return array[np.isfinite(array)]


def ks_statistic(reference, target) -> float | None:
    left = clean(reference)
    right = clean(target)
    if len(left) < 5 or len(right) < 5:
        return None
    return float(stats.ks_2samp(left, right).statistic)


def population_stability_index(reference, target, bins: int = 10) -> float | None:
    left = clean(reference)
    right = clean(target)
    if len(left) < 5 or len(right) < 5:
        return None
    edges = np.unique(np.quantile(left, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges = edges.astype(float)
    edges[0] = -np.inf
    edges[-1] = np.inf
    ref_hist, _ = np.histogram(left, bins=edges)
    tgt_hist, _ = np.histogram(right, bins=edges)
    ref = ref_hist.astype(float)
    tgt = tgt_hist.astype(float)
    if ref.sum() == 0 or tgt.sum() == 0:
        return None
    ref = np.clip(ref / ref.sum(), 1e-6, None)
    tgt = np.clip(tgt / tgt.sum(), 1e-6, None)
    ref = ref / ref.sum()
    tgt = tgt / tgt.sum()
    return float(np.sum((tgt - ref) * np.log(tgt / ref)))


def _histogram_probs(reference, target, bins: int = 20) -> tuple[np.ndarray, np.ndarray] | None:
    left = clean(reference)
    right = clean(target)
    if len(left) < 5 or len(right) < 5:
        return None
    low = float(min(np.min(left), np.min(right)))
    high = float(max(np.max(left), np.max(right)))
    if not np.isfinite(low) or not np.isfinite(high):
        return None
    if high <= low:
        high = low + 1e-6
    edges = np.linspace(low, high, bins + 1)
    ref_hist, _ = np.histogram(left, bins=edges)
    tgt_hist, _ = np.histogram(right, bins=edges)
    ref = ref_hist.astype(float)
    tgt = tgt_hist.astype(float)
    if ref.sum() == 0 or tgt.sum() == 0:
        return None
    return ref / ref.sum(), tgt / tgt.sum()


def js_divergence(reference, target, bins: int = 20) -> float | None:
    probs = _histogram_probs(reference, target, bins=bins)
    if probs is None:
        return None
    left, right = probs
    midpoint = 0.5 * (left + right)

    def kl(source, destination):
        mask = source > 0
        return float(np.sum(source[mask] * np.log(source[mask] / np.clip(destination[mask], 1e-12, None))))

    return 0.5 * kl(left, midpoint) + 0.5 * kl(right, midpoint)


def wasserstein(reference, target) -> float | None:
    left = clean(reference)
    right = clean(target)
    if len(left) < 5 or len(right) < 5:
        return None
    distance = float(stats.wasserstein_distance(left, right))
    scale = float(np.std(left))
    if not np.isfinite(scale) or scale < 1e-8:
        scale = 1.0
    return distance / scale


def histogram_pair(reference, target, bins: int = 18) -> dict | None:
    left = clean(reference)
    right = clean(target)
    if len(left) < 2 or len(right) < 2:
        return None
    low = float(min(np.min(left), np.min(right)))
    high = float(max(np.max(left), np.max(right)))
    if high <= low:
        high = low + 1.0
    edges = np.linspace(low, high, bins + 1)
    ref_hist, _ = np.histogram(left, bins=edges)
    tgt_hist, _ = np.histogram(right, bins=edges)
    return {
        "edges": [float(value) for value in edges],
        "reference": [int(value) for value in ref_hist],
        "target": [int(value) for value in tgt_hist],
    }


def drift_status(ks: float | None, missing: bool = False) -> str:
    if missing or ks is None:
        return "HIGH" if missing else "UNKNOWN"
    if ks < KS_LOW:
        return "LOW"
    if ks < KS_MEDIUM:
        return "MEDIUM"
    return "HIGH"


def compare_vectors(reference, target) -> dict:
    """Kolmogorov-Smirnov, PSI, Jensen-Shannon, and scaled Wasserstein for one feature."""
    missing = len(clean(reference)) < 5 or len(clean(target)) < 5
    ks = ks_statistic(reference, target)
    return {
        "ks": ks,
        "psi": population_stability_index(reference, target),
        "js_divergence": js_divergence(reference, target),
        "wasserstein": wasserstein(reference, target),
        "score": None if ks is None else float(ks),
        "status": "HIGH" if missing else drift_status(ks, missing=False),
        "histogram": histogram_pair(reference, target),
    }
