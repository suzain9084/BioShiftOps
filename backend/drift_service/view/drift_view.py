from __future__ import annotations

from drift_service.model.drift import DriftMetric, DriftRun, ValidationRun
from drift_service.service.constants import scenario_group


def _iso(value):
    return value.isoformat() if value is not None else None


class DriftView:
    @staticmethod
    def run(row: DriftRun, metrics: list[DriftMetric] | None = None) -> dict:
        group = scenario_group(row.scenario_name)
        payload = {
            "id": row.id,
            "reference_dataset_version_id": row.reference_dataset_version_id,
            "target_dataset_version_id": row.target_dataset_version_id,
            "pipeline_version_id": row.pipeline_version_id,
            "model_version_id": row.model_version_id,
            "scenario": row.scenario_name,
            "purpose": group["id"],
            "purpose_title": group["title"],
            "purpose_question": group["question"],
            "overall_score": row.overall_score,
            "risk_score": row.risk_score,
            "risk_label": row.risk_label,
            "summary": row.summary_json or {},
            "created_at": _iso(row.created_at),
        }
        if metrics is not None:
            payload["metrics"] = [DriftView.metric(metric) for metric in metrics]
        return payload

    @staticmethod
    def metric(row: DriftMetric) -> dict:
        return {
            "level": row.level,
            "feature_name": row.feature_name,
            "ks": row.ks,
            "psi": row.psi,
            "js_divergence": row.js_divergence,
            "wasserstein": row.wasserstein,
            "score": row.score,
            "status": row.status,
            "histogram": (row.details_json or {}).get("histogram"),
        }

    @staticmethod
    def validation(row: ValidationRun) -> dict:
        return {
            "id": row.id,
            "model_version_id": row.model_version_id,
            "reference_dataset_version_id": row.reference_dataset_version_id,
            "target_dataset_version_id": row.target_dataset_version_id,
            "drift_run_id": row.drift_run_id,
            "schema_status": row.schema_status,
            "quality_status": row.quality_status,
            "reference_f1": row.reference_f1,
            "target_f1": row.target_f1,
            "performance_drop": row.performance_drop,
            "risk_score": row.risk_score,
            "status": row.status,
            "report": row.report_json or {},
            "created_at": _iso(row.created_at),
        }
