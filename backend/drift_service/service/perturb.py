"""Controlled perturbations applied to an extracted feature table.

Signal-level probes stay in the feature service. These probes change the
table the drift service is about to compare, so a sweep can raise shift
without re-reading the raw recordings.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from drift_service.service.constants import PERTURBATIONS
from drift_service.service.errors import DriftError


def perturb_frame(frame: pd.DataFrame, columns: list[str], perturbation: dict) -> pd.DataFrame:
    kind = str((perturbation or {}).get("kind") or "").strip()
    if kind not in PERTURBATIONS:
        raise DriftError(f"Perturbation must be one of: {', '.join(PERTURBATIONS)}.")
    try:
        severity = float((perturbation or {}).get("severity", 0.25))
    except (TypeError, ValueError) as exc:
        raise DriftError("severity must be a number.") from exc
    try:
        seed = int((perturbation or {}).get("seed", 0))
    except (TypeError, ValueError) as exc:
        raise DriftError("seed must be an integer.") from exc
    if not np.isfinite(severity):
        raise DriftError("severity must be a finite number.")

    out = frame.copy()
    usable = [column for column in columns if column in out.columns]
    rng = np.random.default_rng(seed)
    if kind == "gaussian_noise":
        for column in usable:
            values = pd.to_numeric(out[column], errors="coerce").to_numpy(dtype=float)
            scale = float(np.nanstd(values))
            if not np.isfinite(scale) or scale == 0:
                scale = 1.0
            out[column] = values + rng.normal(0.0, abs(severity) * scale, size=values.shape)
        return out
    if kind == "missing_data":
        fraction = min(max(severity, 0.0), 0.95)
        for column in usable:
            values = pd.to_numeric(out[column], errors="coerce").to_numpy(dtype=float)
            values = values.copy()
            values[rng.random(values.shape[0]) < fraction] = np.nan
            out[column] = values
        return out
    if kind == "drop_modality":
        modality = str((perturbation or {}).get("modality") or "").strip()
        if not modality:
            raise DriftError("modality is required when dropping a modality.")
        prefix = modality + "__"
        for column in usable:
            if column == modality or column.startswith(prefix):
                out[column] = np.nan
        return out
    if kind == "amplitude_scale":
        for column in usable:
            out[column] = pd.to_numeric(out[column], errors="coerce").to_numpy(dtype=float) * float(severity)
        return out
    ratio = min(max(float(severity), 0.05), 1.0)
    if ratio >= 0.999 or len(out) <= 5:
        return out
    keep = min(len(out), max(5, int(round(len(out) * ratio))))
    chosen = np.sort(rng.choice(len(out), size=keep, replace=False))
    return out.iloc[chosen].reset_index(drop=True)
