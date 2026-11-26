"""Summaries and plots computed from cached feature tables."""

from __future__ import annotations

import numpy as np
import pandas as pd

from feature_service.service.constants import EXTRA_GROUPS, FEATURE_GROUPS
from feature_service.service.errors import FeatureError

_ID_COLUMNS = {
    "participant",
    "subject_code",
    "subject_id",
    "label",
    "condition",
    "cohort",
    "window_start",
    "window_end",
}


def feature_columns(frame: pd.DataFrame) -> list[str]:
    names = []
    for column in frame.columns:
        text = str(column)
        if text in _ID_COLUMNS:
            continue
        if "__" in text or text.startswith(("physio.", "neuro.", "behavior.")):
            names.append(text)
    return names


def group_id(name: str) -> str:
    lowered = name.lower()
    for group, _label, _title, prefixes in (*FEATURE_GROUPS, *EXTRA_GROUPS):
        if any(prefix in lowered for prefix in prefixes):
            return group
    return "other"


def overview(frame: pd.DataFrame, dataset: dict, pipeline, feature_set: str) -> dict:
    columns = feature_columns(frame) if not frame.empty else []
    grouped = {group: [] for group, *_rest in FEATURE_GROUPS}
    extras: dict[str, list[str]] = {}
    other: list[str] = []
    for name in columns:
        group = group_id(name)
        if group in grouped:
            grouped[group].append(name)
        elif group == "other":
            other.append(name)
        else:
            extras.setdefault(group, []).append(name)
    groups = [_group_payload(group, label, title, grouped[group]) for group, label, title, _prefixes in FEATURE_GROUPS]
    known = {group: (label, title) for group, label, title, _prefixes in EXTRA_GROUPS}
    for group, names in extras.items():
        label, title = known.get(group, (group.upper(), group))
        groups.append(_group_payload(group, label, title, names))
    if other:
        groups.append(_group_payload("other", "Other", "Other signals", other))
    features = []
    for name in columns:
        stats = _stats(frame[name].to_numpy(dtype=float) if name in frame.columns else [])
        stats["name"] = name
        stats["group"] = group_id(name)
        features.append(stats)
    subjects = _subject_series(frame)
    present = sum(1 for group in groups if group["id"] in {item[0] for item in FEATURE_GROUPS} and group["count"] > 0)
    return {
        "ready": bool(columns) and not frame.empty,
        "summary": {
            "n_features": len(columns),
            "n_rows": int(len(frame)),
            "n_subjects": int(subjects.nunique()) if len(subjects) else 0,
            "n_groups": present,
            "dataset_id": dataset.get("id"),
            "dataset_name": dataset.get("name") or "",
            "dataset_version": dataset.get("version") or "",
            "pipeline_version_id": pipeline.id,
            "pipeline": f"{pipeline.name} {pipeline.version}",
            "feature_set": feature_set,
            "code_version": pipeline.code_version,
            "pipeline_hash": pipeline.pipeline_hash,
        },
        "groups": groups,
        "features": features,
    }


def distribution(frame: pd.DataFrame, feature: str) -> dict:
    columns = feature_columns(frame)
    if feature not in columns:
        raise FeatureError("Feature not found.", 404)
    values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=float)
    stats = _stats(values)
    stats["name"] = feature
    stats["group"] = group_id(feature)
    subjects = _subject_series(frame)
    boxes = []
    series = []
    order = list(dict.fromkeys(subjects.tolist()))
    has_time = "window_start" in frame.columns
    for subject in order:
        mask = subjects.to_numpy() == subject
        column = values[mask]
        summary = _five(column)
        if summary is None:
            continue
        summary["subject"] = str(subject)
        boxes.append(summary)
        points = _temporal(frame.loc[mask], feature, has_time)
        if points["x"]:
            series.append({"subject": str(subject), **points})
    return {
        "feature": feature,
        "stats": stats,
        "histogram": _histogram(values),
        "boxes": boxes,
        "series": series,
        "x_label": "Window start (seconds)" if has_time else "Window index",
    }


def correlation(frame: pd.DataFrame, method: str, group: str | None) -> dict:
    if method not in {"pearson", "spearman"}:
        raise FeatureError("Correlation method must be pearson or spearman.")
    columns = feature_columns(frame)
    if group:
        known = {item[0] for item in (*FEATURE_GROUPS, *EXTRA_GROUPS)} | {"other"}
        if group not in known:
            raise FeatureError("Unknown feature group.")
        columns = [name for name in columns if group_id(name) == group]
    varying = []
    for name in columns:
        series = pd.to_numeric(frame[name], errors="coerce") if name in frame.columns else pd.Series(dtype=float)
        if int(series.notna().sum()) >= 3 and int(series.nunique(dropna=True)) >= 2:
            varying.append(name)
    varying = varying[:16]
    if len(varying) < 2:
        return {
            "method": method,
            "group": group or "",
            "features": varying,
            "matrix": [],
            "message": "Not enough varying features to correlate.",
        }
    matrix = frame[varying].apply(pd.to_numeric, errors="coerce").corr(method=method)
    encoded = []
    for row_name in varying:
        encoded.append([_number(matrix.loc[row_name, column]) for column in varying])
    return {"method": method, "group": group or "", "features": varying, "matrix": encoded, "message": ""}


def _group_payload(group: str, label: str, title: str, names: list[str]) -> dict:
    return {"id": group, "label": label, "title": title, "count": len(names), "features": names}


def _subject_series(frame: pd.DataFrame) -> pd.Series:
    if frame.empty:
        return pd.Series(dtype=str)
    if "subject_code" in frame.columns:
        return frame["subject_code"].astype(str)
    if "participant" in frame.columns:
        return frame["participant"].astype(str)
    return pd.Series(["subject"] * len(frame), index=frame.index)


def _stats(values) -> dict:
    array = np.asarray(values, dtype=float).ravel()
    finite = array[np.isfinite(array)]
    missing = int(len(array) - len(finite))
    if len(finite) == 0:
        return {"mean": None, "std": None, "min": None, "max": None, "median": None, "missing": missing}
    return {
        "mean": float(np.mean(finite)),
        "std": float(np.std(finite)),
        "min": float(np.min(finite)),
        "max": float(np.max(finite)),
        "median": float(np.median(finite)),
        "missing": missing,
    }


def _five(values: np.ndarray) -> dict | None:
    clean = np.asarray(values, dtype=float)
    clean = clean[np.isfinite(clean)]
    if len(clean) == 0:
        return None
    q1, median, q3 = (float(item) for item in np.percentile(clean, [25, 50, 75]))
    iqr = q3 - q1
    low = q1 - 1.5 * iqr
    high = q3 + 1.5 * iqr
    inside = clean[(clean >= low) & (clean <= high)]
    outliers = clean[(clean < low) | (clean > high)]
    sample = clean
    if len(sample) > 400:
        index = np.linspace(0, len(sample) - 1, 400).astype(int)
        sample = sample[index]
    return {
        "min": float(np.min(clean)),
        "max": float(np.max(clean)),
        "q1": q1,
        "median": median,
        "q3": q3,
        "iqr": float(iqr),
        "whisker_low": float(np.min(inside)) if len(inside) else float(np.min(clean)),
        "whisker_high": float(np.max(inside)) if len(inside) else float(np.max(clean)),
        "outliers": [float(item) for item in outliers[:40]],
        "values": [float(item) for item in sample],
    }


def _histogram(values: np.ndarray) -> dict:
    clean = np.asarray(values, dtype=float)
    clean = clean[np.isfinite(clean)]
    if len(clean) == 0:
        return {"centers": [], "counts": [], "edges": []}
    bins = 1 if len(clean) < 2 else min(20, max(8, int(np.sqrt(len(clean)))))
    counts, edges = np.histogram(clean, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    return {
        "centers": [float(item) for item in centers],
        "counts": [int(item) for item in counts],
        "edges": [float(item) for item in edges],
    }


def _temporal(frame: pd.DataFrame, feature: str, has_time: bool) -> dict:
    if frame.empty or feature not in frame.columns:
        return {"x": [], "y": []}
    ordered = frame.sort_values("window_start") if has_time else frame
    y = pd.to_numeric(ordered[feature], errors="coerce").to_numpy(dtype=float)
    if has_time:
        x = pd.to_numeric(ordered["window_start"], errors="coerce").to_numpy(dtype=float)
    else:
        x = np.arange(len(ordered), dtype=float)
    mask = np.isfinite(x) & np.isfinite(y)
    x = x[mask]
    y = y[mask]
    if len(x) > 500:
        index = np.linspace(0, len(x) - 1, 500).astype(int)
        x = x[index]
        y = y[index]
    return {"x": [float(item) for item in x], "y": [float(item) for item in y]}


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number
