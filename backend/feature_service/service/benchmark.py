"""In-memory scaling probe for windowed feature extraction."""

from __future__ import annotations

import time

import numpy as np

from feature_service.service.errors import FeatureError
from feature_service.service.features import extract_window_features
from feature_service.service.signals import window_starts


def scalability_benchmark(n_subjects: list[int] | None = None, duration_sec: float = 12) -> dict:
    """Time windowed feature extraction as subject count and duration grow.

    This does not load a multi-gigabyte archive. It generates the same short
    physiological channels used by the platform probe and extracts windows.
    """
    counts = [int(count) for count in (n_subjects or [4, 8, 12])]
    if not counts or len(counts) > 8:
        raise FeatureError("Provide between 1 and 8 subject counts.")
    if any(count < 1 or count > 64 for count in counts):
        raise FeatureError("Each subject count must be between 1 and 64.")
    duration = float(duration_sec)
    if not 1 <= duration <= 60:
        raise FeatureError("Duration must be between 1 and 60 seconds.")
    window = min(4.0, duration)
    overlap = 0.5
    requested = ["physio.bvp", "physio.eda", "physio.hr", "physio.acc"]
    results = []
    rng = np.random.default_rng(1)
    for count in counts:
        started = time.perf_counter()
        samples = 0
        windows = 0
        for index in range(count):
            for condition in ("rest", "stress"):
                signals = {}
                for kind, canonical, fs in (
                    ("bvp", "physio.bvp", 32),
                    ("eda", "physio.eda", 8),
                    ("hr", "physio.hr", 1),
                    ("acc", "physio.acc", 16),
                ):
                    times, values = _channel(kind, condition, fs, duration, rng, index)
                    samples += int(np.size(values))
                    signals[canonical] = (times, values)
                starts = window_starts(duration, window, overlap)
                if not starts and duration >= window * 0.5:
                    starts = [0.0]
                for start in starts:
                    extract_window_features(signals, requested, start, start + window)
                    windows += 1
        elapsed = max(time.perf_counter() - started, 1e-6)
        megabytes = samples * 8 / (1024 * 1024)
        results.append(
            {
                "subjects": count,
                "duration_sec": duration,
                "seconds": elapsed,
                "throughput_subjects_per_second": count / elapsed,
                "megabytes_touched": megabytes,
                "windows": windows,
            }
        )
    return {
        "note": "In-memory scaling probe of windowed feature extraction. Full archive onboarding still runs one subject at a time and does not require the whole recording in RAM.",
        "window_seconds": window,
        "results": results,
    }


def _channel(kind: str, condition: str, fs: float, duration: float, rng: np.random.Generator, participant_index: int):
    n = max(4, int(fs * duration))
    times = np.arange(n) / fs
    shift = (participant_index - 2) * 0.05
    rates = {"rest": 64, "baseline": 66, "stress": 96, "exercise": 142}
    hr = rates.get(condition, 70) + shift * 20
    if kind == "bvp":
        phase = rng.uniform(0, 2 * np.pi)
        values = np.sin(2 * np.pi * (hr / 60.0) * times + phase)
        values += 0.18 * np.sin(2 * np.pi * (hr / 30.0) * times)
        values = values + rng.normal(0, 0.05, n)
    elif kind == "eda":
        base = {"rest": 0.35, "baseline": 0.42, "stress": 1.45, "exercise": 1.15}.get(condition, 0.5)
        base += shift
        drift = np.linspace(0, 0.45 if condition in {"stress", "exercise"} else 0.05, n)
        values = base + drift + 0.04 * np.sin(2 * np.pi * 0.08 * times) + rng.normal(0, 0.03, n)
    elif kind == "hr":
        values = hr + (2.2 if condition in {"stress", "exercise"} else 0.8) * np.sin(2 * np.pi * 0.07 * times)
        values = values + rng.normal(0, 0.7 if condition == "rest" else 1.5, n)
    elif kind == "acc":
        scale = {"rest": 0.04, "baseline": 0.07, "stress": 0.2, "exercise": 1.1}.get(condition, 0.1)
        values = rng.normal(0, scale, size=(n, 3))
        values[:, 1] += 0.02
        return times, values
    else:
        values = rng.normal(0, 1, n)
    return times, np.asarray(values, dtype=float)
