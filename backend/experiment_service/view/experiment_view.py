from __future__ import annotations

from experiment_service.model.experiment import Experiment, ExperimentLog, ExperimentMetric, Job, ModelVersion


def _iso(value):
    return value.isoformat() if value is not None else None


class ExperimentView:
    @staticmethod
    def experiment(row: Experiment, with_summary: bool = False) -> dict:
        metrics = (row.summary_json or {}).get("metrics") or {}
        payload = {
            "id": row.id,
            "name": row.name,
            "dataset_id": row.dataset_id,
            "dataset_version_id": row.dataset_id,
            "dataset_version": row.dataset_version,
            "pipeline_version_id": row.pipeline_version_id,
            "pipeline_hash": row.pipeline_hash,
            "feature_set_version": row.feature_set_version,
            "feature_checksum": row.feature_checksum,
            "feature_artifact_ids": list(row.feature_artifact_ids or []),
            "model_type": row.model_type,
            "hyperparameters": row.hyperparameters_json or {},
            "split_strategy": row.split_strategy,
            "n_splits": row.n_splits,
            "group_by": row.group_by,
            "seed": row.seed,
            "status": row.status,
            "config_hash": row.config_hash,
            "error_message": row.error_message,
            "reproduced_from": row.source_experiment_id,
            "created_at": _iso(row.created_at),
            "started_at": _iso(row.started_at),
            "finished_at": _iso(row.finished_at),
            "f1_macro": metrics.get("f1_macro"),
        }
        if with_summary:
            payload["summary"] = row.summary_json or {}
        return payload

    @staticmethod
    def metric(row: ExperimentMetric) -> dict:
        return {
            "metric_name": row.metric_name,
            "metric_value": row.metric_value,
            "split_index": row.split_index,
        }

    @staticmethod
    def log(row: ExperimentLog) -> dict:
        return {"level": row.level, "message": row.message, "created_at": _iso(row.created_at)}

    @staticmethod
    def job(row: Job) -> dict:
        return {
            "id": row.id,
            "job_type": row.job_type,
            "status": row.status,
            "experiment_id": row.experiment_id,
            "error_message": row.error_message,
            "result": row.result_json or {},
            "created_at": _iso(row.created_at),
            "started_at": _iso(row.started_at),
            "finished_at": _iso(row.finished_at),
        }

    @staticmethod
    def model(row: ModelVersion) -> dict:
        metrics = row.metrics_json or {}
        artifact_ids = list(row.feature_artifact_ids or [])
        chain = [
            {"type": "pipeline_version", "id": str(row.pipeline_version_id)},
            {"type": "feature_set", "id": row.feature_set_version},
        ]
        chain.extend({"type": "feature_artifact", "id": str(artifact_id)} for artifact_id in artifact_ids)
        chain.append({"type": "experiment", "id": str(row.experiment_id)})
        chain.append({"type": "model_version", "id": str(row.id)})
        return {
            "id": row.id,
            "model_id": row.model_id,
            "name": row.model.name if row.model else "",
            "description": row.model.description if row.model else "",
            "version": row.version,
            "experiment_id": row.experiment_id,
            "dataset_id": row.dataset_id,
            "dataset_version_id": row.dataset_id,
            "dataset_version": row.dataset_version,
            "pipeline_version_id": row.pipeline_version_id,
            "pipeline_hash": row.pipeline_hash,
            "feature_set_version": row.feature_set_version,
            "feature_checksum": row.feature_checksum,
            "feature_artifact_ids": artifact_ids,
            "metrics": metrics,
            "f1_macro": metrics.get("f1_macro"),
            "roc_auc": metrics.get("roc_auc"),
            "average_precision": metrics.get("average_precision"),
            "balanced_accuracy": metrics.get("balanced_accuracy"),
            "brier": metrics.get("brier"),
            "fit_seconds": metrics.get("fit_seconds"),
            "status": row.status,
            "size_bytes": row.size_bytes,
            "created_at": _iso(row.created_at),
            "chain": chain,
        }
