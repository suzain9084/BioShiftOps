"""Windowed physiological feature extraction."""

from __future__ import annotations

import numpy as np

from feature_service.service.signals import slice_time

UNIVARIATE_STATS = ("mean", "std", "min", "max", "rms", "slope", "diff_std")
ACC_STATS = ("mag_mean", "mag_std", "mag_rms", "x_mean", "y_mean", "z_mean")


def feature_names_for_signal(signal: str) -> list[str]:
    if signal == "physio.acc":
        return [f"{signal}__{stat}" for stat in ACC_STATS]
    return [f"{signal}__{stat}" for stat in UNIVARIATE_STATS]


def feature_names(signals: list[str]) -> list[str]:
    names: list[str] = []
    for signal in signals:
        names.extend(feature_names_for_signal(signal))
    return names


def _slope(times: np.ndarray, values: np.ndarray) -> float:
    if len(values) < 4 or len(times) != len(values):
        return float("nan")
    order = np.argsort(times)
    x = times[order]
    y = values[order]
    if float(np.ptp(x)) == 0:
        return 0.0
    try:
        coefficient = np.polyfit(x, y, 1)[0]
    except Exception:
        return float("nan")
    return float(coefficient)


def univariate_features(times: np.ndarray, values: np.ndarray) -> dict[str, float]:
    clean_mask = np.isfinite(values)
    clean_values = values[clean_mask]
    clean_times = times[clean_mask] if len(times) == len(values) else np.arange(len(clean_values), dtype=float)
    empty = {stat: float("nan") for stat in UNIVARIATE_STATS}
    if len(clean_values) < 4:
        return empty
    diffs = np.diff(clean_values)
    return {
        "mean": float(np.mean(clean_values)),
        "std": float(np.std(clean_values)),
        "min": float(np.min(clean_values)),
        "max": float(np.max(clean_values)),
        "rms": float(np.sqrt(np.mean(np.square(clean_values)))),
        "slope": _slope(clean_times, clean_values),
        "diff_std": float(np.std(diffs)) if len(diffs) else 0.0,
    }


def accelerometer_features(times: np.ndarray, values: np.ndarray) -> dict[str, float]:
    empty = {stat: float("nan") for stat in ACC_STATS}
    array = np.asarray(values, dtype=float)
    if array.ndim == 1:
        array = array.reshape(-1, 1)
    if array.shape[0] < 4:
        return empty
    finite_rows = np.all(np.isfinite(array), axis=1)
    array = array[finite_rows]
    if array.shape[0] < 4:
        return empty
    if array.shape[1] == 1:
        magnitude = np.abs(array[:, 0])
        axes = [array[:, 0], np.zeros(len(array)), np.zeros(len(array))]
    else:
        used = array[:, :3]
        if used.shape[1] < 3:
            pad = np.zeros((len(used), 3 - used.shape[1]))
            used = np.column_stack([used, pad])
        magnitude = np.sqrt(np.sum(np.square(used), axis=1))
        axes = [used[:, 0], used[:, 1], used[:, 2]]
    return {
        "mag_mean": float(np.mean(magnitude)),
        "mag_std": float(np.std(magnitude)),
        "mag_rms": float(np.sqrt(np.mean(np.square(magnitude)))),
        "x_mean": float(np.mean(axes[0])),
        "y_mean": float(np.mean(axes[1])),
        "z_mean": float(np.mean(axes[2])),
    }


def features_for_window(signal: str, times: np.ndarray, values: np.ndarray) -> dict[str, float]:
    if signal == "physio.acc":
        stats = accelerometer_features(times, values)
    else:
        stats = univariate_features(times, values)
    return {f"{signal}__{name}": value for name, value in stats.items()}


def empty_feature_row(signals: list[str]) -> dict[str, float]:
    return {name: float("nan") for name in feature_names(signals)}


def extract_window_features(
    signals: dict[str, tuple[np.ndarray, np.ndarray]],
    requested: list[str],
    start: float,
    end: float,
) -> dict[str, float]:
    row = empty_feature_row(requested)
    for name in requested:
        if name not in signals:
            continue
        times, values = signals[name]
        sliced_values = slice_time(times, values, start, end)
        if sliced_values.size == 0:
            continue
        sliced_times = times[(times >= start) & (times < end)]
        if sliced_values.ndim == 2 and len(sliced_times) != sliced_values.shape[0]:
            continue
        row.update(features_for_window(name, sliced_times, sliced_values))
    return row
