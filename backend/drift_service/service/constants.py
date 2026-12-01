"""Shift scenarios and the research thresholds for a revalidation decision."""

from __future__ import annotations

CODE_VERSION = "1.0.0"

# Experimental decision thresholds for this platform. They are not a
# medical device certification and not a clinical safety claim.
# Equal weights across the drift vector. A missing component is left out and the
# remaining weights are rescaled so they still sum to 1. These are project
# choices, not universal thresholds.
REVALIDATION_WEIGHTS = {
    "quality": 0.20,
    "raw": 0.20,
    "feature": 0.20,
    "latent": 0.20,
    "prediction": 0.20,
}
QUALITY_COMPONENTS = ("missing", "range", "continuity", "schema", "integrity")
TAU_ACCEPT = 0.22
TAU_REVIEW = 0.40
PERFORMANCE_DROP_ACCEPT = 0.05
PERFORMANCE_DROP_REVIEW = 0.12

# Display bands for a Kolmogorov-Smirnov statistic. They are not universal PSI rules.
KS_LOW = 0.10
KS_MEDIUM = 0.20

DECISIONS = (
    "VALIDATED",
    "VALIDATED WITH WARNING",
    "REVALIDATION REQUIRED",
    "INCOMPATIBLE",
)

COMPARISON_SCENARIOS = ("identical", "cross_dataset", "cohort_split", "context_shift")
PERTURBATIONS = ("gaussian_noise", "missing_data", "drop_modality", "amplitude_scale", "resample")
SCENARIO_ALIASES = {"condition_split": "context_shift"}

# Three purposes. Validation and diagnostics use recorded rows.
# Robustness scenarios damage a copy of the reference table.
SCENARIO_GROUPS = (
    {
        "id": "validation",
        "title": "Real-world validation",
        "question": "Does the model generalize to new data?",
        "scenarios": ("cross_dataset", "cohort_split", "context_shift"),
    },
    {
        "id": "robustness",
        "title": "Controlled robustness testing",
        "question": "How does the model behave when data quality or sensor characteristics change?",
        "scenarios": PERTURBATIONS,
    },
    {
        "id": "diagnostic",
        "title": "Diagnostic testing",
        "question": "Does the drift detection pipeline work correctly?",
        "scenarios": ("identical",),
    },
)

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

DISCLAIMER = (
    "Revalidation states are experimental MLOps decisions for this research platform. "
    "They are not a medical device certification and not a clinical safety claim."
)


def scenario_group(name: str) -> dict:
    """Purpose of a scenario name, including perturbation labels such as gaussian_noise:0.4."""
    raw = str(name or "").split(":", 1)[0].strip()
    key = SCENARIO_ALIASES.get(raw, raw)
    for group in SCENARIO_GROUPS:
        if key in group["scenarios"]:
            return group
    return {"id": "unknown", "title": "Uncategorized", "question": "", "scenarios": ()}
