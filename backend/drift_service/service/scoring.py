"""Score a saved model on a feature table, and refit it on a cohort slice."""

from __future__ import annotations

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold

from drift_service.service.errors import DriftError


def load_estimator(artifact_path: str):
    try:
        bundle = joblib.load(artifact_path)
    except Exception as exc:
        raise DriftError("The trained model file could not be loaded.") from exc
    if not isinstance(bundle, dict) or "estimator" not in bundle:
        raise DriftError("The trained model file is missing its estimator.")
    names = bundle.get("feature_names") or []
    return bundle["estimator"], [str(name) for name in names]


def positive_probabilities(estimator, frame: pd.DataFrame, columns: list[str]) -> np.ndarray | None:
    if frame is None or frame.empty or not hasattr(estimator, "predict_proba"):
        return None
    try:
        probabilities = estimator.predict_proba(_matrix(frame, columns))
    except Exception:
        return None
    if probabilities.ndim != 2 or probabilities.shape[1] < 2:
        return None
    return np.asarray(probabilities[:, 1], dtype=float)


def macro_f1(estimator, frame: pd.DataFrame, columns: list[str]) -> float | None:
    """Score a fitted model. Returns None when the slice has fewer than two classes."""
    if frame is None or frame.empty or "label" not in frame.columns:
        return None
    work = frame.dropna(subset=["label"])
    if work.empty or work["label"].nunique() < 2:
        return None
    try:
        predicted = estimator.predict(_matrix(work, columns))
    except Exception:
        return None
    labels = work["label"].to_numpy()
    try:
        return float(f1_score(labels, predicted, average="macro", zero_division=0))
    except Exception:
        return None


def refit_cohort(estimator, frame: pd.DataFrame, columns: list[str]) -> tuple[object, float | None]:
    """Fit a copy on the reference cohort and return its subject-wise macro-F1."""
    if frame is None or frame.empty or "label" not in frame.columns:
        return estimator, None
    work = frame.dropna(subset=["label"])
    if work.empty or work["label"].nunique() < 2:
        return estimator, None
    group_column = "participant" if "participant" in work.columns else "subject_code"
    if group_column not in work.columns:
        return estimator, None
    try:
        model = clone(estimator)
    except Exception:
        return estimator, None
    matrix = _matrix(work, columns)
    labels = work["label"].to_numpy()
    groups = work[group_column].astype(str).to_numpy()
    unique_groups = np.unique(groups)
    held_out = None
    if len(unique_groups) >= 3:
        splitter = GroupKFold(n_splits=min(3, len(unique_groups)))
        scores = []
        for train_index, test_index in splitter.split(matrix, labels, groups):
            if len(np.unique(labels[train_index])) < 2 or len(test_index) == 0:
                continue
            fold = clone(estimator)
            fold.fit(matrix[train_index], labels[train_index])
            predicted = fold.predict(matrix[test_index])
            scores.append(float(f1_score(labels[test_index], predicted, average="macro", zero_division=0)))
        if scores:
            held_out = float(np.mean(scores))
    model.fit(matrix, labels)
    return model, held_out


def _matrix(frame: pd.DataFrame, columns: list[str]) -> np.ndarray:
    return frame.reindex(columns=columns).apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
