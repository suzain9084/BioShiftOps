"""Canonical signals and the default preprocessing pipeline."""

from __future__ import annotations

CODE_VERSION = "1.0.0"

CANONICAL_SIGNALS = [
    "physio.bvp",
    "physio.eda",
    "physio.temperature",
    "physio.acc",
    "physio.hr",
    "physio.ibi",
    "neuro.eeg",
    "neuro.fnirs",
    "behavior.eye",
]

ALIASES = {
    "bvp": "physio.bvp",
    "blood_volume_pulse": "physio.bvp",
    "ppg": "physio.bvp",
    "eda": "physio.eda",
    "gsr": "physio.eda",
    "electrodermal": "physio.eda",
    "temp": "physio.temperature",
    "temperature": "physio.temperature",
    "skin_temperature": "physio.temperature",
    "acc": "physio.acc",
    "accelerometer": "physio.acc",
    "accel": "physio.acc",
    "hr": "physio.hr",
    "heart_rate": "physio.hr",
    "ibi": "physio.ibi",
    "rr": "physio.ibi",
    "eeg": "neuro.eeg",
    "fnirs": "neuro.fnirs",
    "hbo": "neuro.fnirs",
    "eye": "behavior.eye",
    "gaze": "behavior.eye",
}

DEFAULT_PIPELINE = {
    "pipeline_name": "physio_standard",
    "window": {"duration_seconds": 16, "overlap": 0.5},
    "normalization": {"method": "zscore"},
    "filter": {"method": "none", "window_samples": 1},
    "signals": [
        "physio.bvp",
        "physio.eda",
        "physio.temperature",
        "physio.acc",
        "physio.hr",
    ],
    "feature_set": "physio_features_v4",
}

PERTURBATIONS = (
    "gaussian_noise",
    "missing_data",
    "drop_modality",
    "amplitude_scale",
    "resample",
)

# Primary groups shown on the explorer even when a dataset has none of them.
FEATURE_GROUPS = (
    ("bvp", "BVP", "Blood Volume Pulse", ("physio.bvp",)),
    ("acc", "ACC", "Accelerometer", ("physio.acc",)),
    ("eda", "EDA", "Electrodermal Activity", ("physio.eda",)),
    ("temp", "TEMP", "Temperature", ("physio.temperature",)),
)

EXTRA_GROUPS = (
    ("hr", "HR", "Heart rate", ("physio.hr",)),
    ("ibi", "IBI", "Inter-beat interval", ("physio.ibi",)),
    ("eeg", "EEG", "Electroencephalography", ("neuro.eeg",)),
    ("fnirs", "fNIRS", "Functional near-infrared spectroscopy", ("neuro.fnirs",)),
    ("eye", "Eye", "Eye tracking", ("behavior.eye",)),
)
