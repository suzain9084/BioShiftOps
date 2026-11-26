"""Representation drift, quality drift, schema compatibility, and the revalidation label."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer

from drift_service.service.constants import (
    PERFORMANCE_DROP_ACCEPT,
    PERFORMANCE_DROP_REVIEW,
    REVALIDATION_WEIGHTS,
    TAU_ACCEPT,
    TAU_REVIEW,
)
from drift_service.service.metrics import compare_vectors


def clip01(value: float | None) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return float(min(1.0, max(0.0, value)))


def band(score: float | None) -> str:
    if score is None or not np.isfinite(score):
        return "UNKNOWN"
    if score < 0.10:
        return "LOW"
    if score < 0.20:
        return "MEDIUM"
    return "HIGH"


def schema_status(frame: pd.DataFrame, required: list[str]) -> str:
    if not required:
        return "PASS"
    present = []
    for signal in required:
        columns = [column for column in frame.columns if str(column).startswith(signal + "__")]
        if not columns:
            continue
        values = frame[columns].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        if np.isfinite(values).any():
            present.append(signal)
    if len(present) == len(required):
        return "PASS"
    if len(present) >= 2:
        return "WARNING"
    return "FAIL"


def quality_score(reference: pd.DataFrame, target: pd.DataFrame, columns: list[str], ref_report, tgt_report) -> float:
    def rate(frame: pd.DataFrame) -> float:
        array = frame.reindex(columns=columns).apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        if array.size == 0:
            return 1.0
        return float(np.mean(~np.isfinite(array)))

    parts = [min(1.0, abs(rate(target) - rate(reference)) / 0.5)]
    if ref_report is not None and tgt_report is not None and ref_report.get("id") != tgt_report.get("id"):
        left = ref_report.get("components") or {}
        right = tgt_report.get("components") or {}
        keys = [key for key in left if key in right]
        numeric = []
        for key in keys:
            try:
                numeric.append(abs(float(left[key]) - float(right[key])))
            except (TypeError, ValueError):
                continue
        if numeric:
            parts.append(float(np.mean(numeric)))
    return float(np.mean(parts))


def representation(reference: pd.DataFrame, target: pd.DataFrame, columns: list[str]) -> dict:
    """Shift of the feature cloud after a shared PCA projection."""
    if len(reference) < 4 or len(target) < 4 or not columns:
        return {"score": None, "reference": None, "target": None}
    imputer = SimpleImputer(strategy="median")
    try:
        ref_x = imputer.fit_transform(reference.reindex(columns=columns).apply(pd.to_numeric, errors="coerce"))
        tgt_x = imputer.transform(target.reindex(columns=columns).apply(pd.to_numeric, errors="coerce"))
    except Exception:
        return {"score": None, "reference": None, "target": None}
    components = int(min(2, ref_x.shape[0], ref_x.shape[1], tgt_x.shape[0]))
    if components < 1:
        return {"score": None, "reference": None, "target": None}
    pca = PCA(n_components=components, random_state=0)
    z_ref = pca.fit_transform(ref_x)
    z_tgt = pca.transform(tgt_x)
    scores = []
    for index in range(components):
        compared = compare_vectors(z_ref[:, index], z_tgt[:, index])
        if compared["ks"] is not None:
            scores.append(compared["ks"])
    center = z_ref.mean(axis=0)
    radius = float(np.mean(np.linalg.norm(z_ref - center, axis=1)))
    distance = float(np.linalg.norm(z_tgt.mean(axis=0) - center))
    geometric = clip01(distance / (radius + 1e-6))
    statistical = float(np.mean(scores)) if scores else geometric
    values = [value for value in (statistical, geometric) if value is not None]
    score = None if not values else float(np.mean(values))
    return {
        "score": clip01(score),
        "ks": statistical,
        "centroid": geometric,
        "reference": _take(z_ref),
        "target": _take(z_tgt),
    }


def combine(components: dict) -> tuple[float | None, dict]:
    active = {name: REVALIDATION_WEIGHTS[name] for name, value in components.items() if value is not None and name in REVALIDATION_WEIGHTS}
    weight_sum = sum(active.values()) or 1.0
    weights = {name: active[name] / weight_sum for name in active}
    if not weights:
        return None, {}
    risk = float(sum(weights[name] * float(components[name]) for name in weights))
    return risk, weights


def decision(risk: float | None, drop: float | None, schema: str) -> str:
    if schema == "FAIL":
        return "INCOMPATIBLE"
    if risk is None:
        return "VALIDATED WITH WARNING"
    drop_value = 0.0 if drop is None else drop
    if risk < TAU_ACCEPT and drop_value < PERFORMANCE_DROP_ACCEPT:
        return "VALIDATED"
    if risk < TAU_REVIEW and drop_value < PERFORMANCE_DROP_REVIEW:
        return "VALIDATED WITH WARNING"
    return "REVALIDATION REQUIRED"


def _take(points: np.ndarray) -> list[list[float]]:
    if len(points) > 250:
        index = np.linspace(0, len(points) - 1, 250).astype(int)
        points = points[index]
    return [[float(row[0]), float(row[1] if points.shape[1] > 1 else 0.0)] for row in points]
