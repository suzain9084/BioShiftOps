"""Representation drift, quality drift, schema compatibility, and the revalidation label."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer

from drift_service.service.constants import (
    PERFORMANCE_DROP_ACCEPT,
    PERFORMANCE_DROP_REVIEW,
    QUALITY_COMPONENTS,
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


def quality_drift(ref_report, tgt_report) -> dict:
    """Absolute change in each quality component, plus the two overall quality scores."""
    left = (ref_report or {}).get("components") or {}
    right = (tgt_report or {}).get("components") or {}
    parts = []
    deltas = []
    for key in QUALITY_COMPONENTS:
        reference = _unit(left.get(key))
        target = _unit(right.get(key))
        if reference is None or target is None:
            continue
        delta = abs(reference - target)
        parts.append({"id": key, "score": delta, "value": delta, "reference": reference, "target": target})
        deltas.append(delta)
    return {
        "score": None if not deltas else float(np.mean(deltas)),
        "parts": parts,
        "reference": _report_overall(ref_report),
        "target": _report_overall(tgt_report),
    }


def representation(reference: pd.DataFrame, target: pd.DataFrame, columns: list[str], encoded=None) -> dict:
    """Compare z = f_θ(X) when the model has a hidden layer, otherwise the feature principal components."""
    empty = {"score": None, "reference": None, "target": None, "dimensions": [], "centroid": None, "source": None, "tsne": None}
    z_ref = z_tgt = None
    source = None
    if encoded is not None:
        z_ref, z_tgt = encoded
        if _usable_latent(z_ref, z_tgt):
            source = "encoder"
        else:
            z_ref = z_tgt = None
    embed_ref = embed_tgt = None
    if z_ref is None:
        projected = _project_features(reference, target, columns)
        if projected is None:
            return empty
        z_ref, z_tgt, embed_ref, embed_tgt = projected
        source = "pca"
    else:
        embed_ref, embed_tgt = z_ref, z_tgt
    dimensions = []
    width = min(int(z_ref.shape[1]), 8)
    for index in range(width):
        dimensions.append(compare_vectors(z_ref[:, index], z_tgt[:, index]))
    ks_values = [item["ks"] for item in dimensions if item.get("ks") is not None]
    statistical = float(np.mean(ks_values)) if ks_values else None
    center = z_ref.mean(axis=0)
    radius = float(np.mean(np.linalg.norm(z_ref - center, axis=1)))
    geometric = clip01(float(np.linalg.norm(z_tgt.mean(axis=0) - center)) / (radius + 1e-6))
    display_ref, display_tgt = _display_plane(z_ref, z_tgt)
    return {
        "score": clip01(statistical if statistical is not None else geometric),
        "ks": statistical,
        "centroid": geometric,
        "dimensions": dimensions,
        "source": source,
        "reference": _take(display_ref) if display_ref is not None else None,
        "target": _take(display_tgt) if display_tgt is not None else None,
        "tsne": _tsne(embed_ref, embed_tgt),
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


def _unit(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return float(min(1.0, max(0.0, number)))


def _report_overall(report) -> float | None:
    if not report:
        return None
    stored = _unit(report.get("overall"))
    if stored is not None:
        return stored
    components = report.get("components") or {}
    values = [_unit(components.get(key)) for key in QUALITY_COMPONENTS]
    values = [value for value in values if value is not None]
    if not values:
        return None
    return float(np.mean(values))


def _usable_latent(reference, target) -> bool:
    if reference is None or target is None:
        return False
    ref = np.asarray(reference, dtype=float)
    tgt = np.asarray(target, dtype=float)
    return ref.ndim == 2 and tgt.ndim == 2 and ref.shape[1] == tgt.shape[1] and len(ref) >= 4 and len(tgt) >= 4 and ref.shape[1] >= 1


def _project_features(reference: pd.DataFrame, target: pd.DataFrame, columns: list[str]):
    if len(reference) < 4 or len(target) < 4 or not columns:
        return None
    imputer = SimpleImputer(strategy="median")
    try:
        ref_x = imputer.fit_transform(reference.reindex(columns=columns).apply(pd.to_numeric, errors="coerce"))
        tgt_x = imputer.transform(target.reindex(columns=columns).apply(pd.to_numeric, errors="coerce"))
    except Exception:
        return None
    width = int(min(2, ref_x.shape[0], ref_x.shape[1], tgt_x.shape[0]))
    if width < 1:
        return None
    pca = PCA(n_components=width, random_state=0)
    return pca.fit_transform(ref_x), pca.transform(tgt_x), ref_x, tgt_x


def _display_plane(reference: np.ndarray, target: np.ndarray):
    if reference.shape[1] <= 2:
        return reference, target
    width = int(min(2, reference.shape[0], reference.shape[1], target.shape[0]))
    if width < 1:
        return None, None
    pca = PCA(n_components=width, random_state=0)
    return pca.fit_transform(reference), pca.transform(target)


def _tsne(reference: np.ndarray, target: np.ndarray):
    """Exploratory embedding. It does not replace the distribution scores."""
    ref = _subsample(reference, 120)
    tgt = _subsample(target, 120)
    if len(ref) < 5 or len(tgt) < 5:
        return None
    stacked = np.vstack([ref, tgt])
    perplexity = min(30, len(stacked) - 1)
    if perplexity < 5:
        return None
    try:
        from sklearn.manifold import TSNE

        points = TSNE(
            n_components=2,
            random_state=0,
            perplexity=perplexity,
            init="pca",
            learning_rate="auto",
            max_iter=250,
        ).fit_transform(stacked)
    except Exception:
        return None
    return {"reference": _take(points[: len(ref)]), "target": _take(points[len(ref) :])}


def _subsample(points: np.ndarray, limit: int) -> np.ndarray:
    if len(points) <= limit:
        return points
    index = np.linspace(0, len(points) - 1, limit).astype(int)
    return points[index]


def _take(points: np.ndarray) -> list[list[float]]:
    if len(points) > 250:
        index = np.linspace(0, len(points) - 1, 250).astype(int)
        points = points[index]
    return [[float(row[0]), float(row[1] if points.shape[1] > 1 else 0.0)] for row in points]
