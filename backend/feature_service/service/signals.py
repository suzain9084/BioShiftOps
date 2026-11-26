"""Signal loading, windowing, and controlled perturbations."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from feature_service.service.errors import FeatureError


def load_signal_csv(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Return times and a 1-D or 2-D value array."""
    if not path.exists() or path.stat().st_size == 0:
        return np.array([]), np.array([])
    frame = pd.read_csv(path)
    if frame.empty:
        return np.array([]), np.array([])
    columns = list(frame.columns)
    time_candidates = [c for c in columns if str(c).lower() in {"time", "time_sec", "timestamp", "t", "sec"}]
    if time_candidates:
        times = pd.to_numeric(frame[time_candidates[0]], errors="coerce").to_numpy(dtype=float)
        value_frame = frame.drop(columns=[time_candidates[0]])
    else:
        value_frame = frame
        times = np.arange(len(frame), dtype=float)
    numeric = value_frame.apply(pd.to_numeric, errors="coerce")
    values = numeric.to_numpy(dtype=float)
    if values.ndim == 2 and values.shape[1] == 1:
        values = values[:, 0]
    finite_time = np.isfinite(times)
    times = times[finite_time]
    values = values[finite_time]
    return times, values


def moving_average(values: np.ndarray, window: int) -> np.ndarray:
    window = int(window)
    if window <= 1 or values.size == 0:
        return values
    if values.ndim == 1:
        if len(values) < window:
            return values
        kernel = np.ones(window) / window
        filled = np.nan_to_num(values.astype(float), nan=0.0)
        return np.convolve(filled, kernel, mode="same")
    columns = [moving_average(values[:, i], window) for i in range(values.shape[1])]
    return np.column_stack(columns)


def window_starts(duration: float, window: float, overlap: float) -> list[float]:
    if window <= 0:
        raise FeatureError("Window duration must be positive.")
    if not 0 <= overlap < 1:
        raise FeatureError("Overlap must be in the range [0, 1).")
    step = window * (1.0 - overlap)
    starts: list[float] = []
    cursor = 0.0
    guard = 0
    while cursor + window <= duration + 1e-6:
        starts.append(round(cursor, 6))
        cursor += step
        guard += 1
        if guard > 100000:
            break
    return starts


def slice_time(times: np.ndarray, values: np.ndarray, start: float, end: float) -> np.ndarray:
    if len(times) == 0:
        return np.array([])
    mask = (times >= start) & (times < end)
    return values[mask]


def finite_values(values: np.ndarray) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    return array[np.isfinite(array)]


def perturb_signal(
    times: np.ndarray,
    values: np.ndarray,
    *,
    kind: str,
    severity: float,
    rng: np.random.Generator,
    modality: str,
    target_modality: str | None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Apply a research perturbation. Returning None drops the modality."""
    if kind in {"none", "identical", ""}:
        return times, values
    if kind == "drop_modality":
        if modality == target_modality:
            return None
        return times, values
    if values.size == 0:
        return times, values
    if kind == "gaussian_noise":
        scale = float(np.nanstd(values))
        if not np.isfinite(scale) or scale == 0:
            scale = 1.0
        noise = rng.normal(0.0, abs(severity) * scale, size=values.shape)
        return times, values + noise
    if kind == "missing_data":
        out = np.array(values, copy=True, dtype=float)
        fraction = min(max(severity, 0.0), 0.95)
        drop = rng.random(out.shape[0]) < fraction
        out[drop] = np.nan
        return times, out
    if kind == "amplitude_scale":
        return times, values * float(severity)
    if kind == "resample":
        ratio = min(max(float(severity), 0.05), 1.0)
        new_n = max(4, int(round(len(values) * ratio)))
        if len(times) < 2:
            return times, values
        new_t = np.linspace(float(times[0]), float(times[-1]), new_n)
        if values.ndim == 1:
            filled = pd.Series(values).interpolate(limit_direction="both").to_numpy()
            new_v = np.interp(new_t, times, np.nan_to_num(filled, nan=0.0))
        else:
            cols = []
            for i in range(values.shape[1]):
                filled = pd.Series(values[:, i]).interpolate(limit_direction="both").to_numpy()
                cols.append(np.interp(new_t, times, np.nan_to_num(filled, nan=0.0)))
            new_v = np.column_stack(cols)
        return new_t, new_v
    raise FeatureError(f"Unknown perturbation '{kind}'.")
