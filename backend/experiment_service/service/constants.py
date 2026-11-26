"""Training choices owned by the experiment service."""

from __future__ import annotations

CODE_VERSION = "1.0.0"

MODEL_TYPES = ("logistic_regression", "random_forest", "compact_nn", "torch_mlp")
SPLIT_STRATEGIES = ("group_kfold", "group_shuffle_split", "leave_one_subject_out")
GROUP_COLUMNS = ("participant", "subject_code", "subject_id")
MODEL_STATUSES = (
    "EXPERIMENTAL",
    "CANDIDATE",
    "VALIDATED",
    "VALIDATED WITH WARNING",
    "REVALIDATION REQUIRED",
    "INCOMPATIBLE",
    "ARCHIVED",
)
EXPERIMENT_STATUSES = ("QUEUED", "RUNNING", "FAILED", "COMPLETED")

METADATA_COLUMNS = (
    "participant",
    "subject_code",
    "subject_id",
    "label",
    "condition",
    "cohort",
    "window_start",
    "window_end",
)

COMPARE_METRICS = (
    ("f1_macro", "higher"),
    ("roc_auc", "higher"),
    ("average_precision", "higher"),
    ("balanced_accuracy", "higher"),
    ("brier", "lower"),
    ("fit_seconds", "lower"),
)
