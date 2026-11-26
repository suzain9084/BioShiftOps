from __future__ import annotations

from feature_service.model.feature import FeatureArtifact, PipelineVersion


def _iso(value):
    return value.isoformat() if value is not None else None


class FeatureView:
    @staticmethod
    def pipeline(row: PipelineVersion) -> dict:
        return {
            "id": row.id,
            "name": row.name,
            "version": row.version,
            "config": row.config_json,
            "code_version": row.code_version,
            "pipeline_hash": row.pipeline_hash,
            "created_at": _iso(row.created_at),
        }

    @staticmethod
    def artifact(row: FeatureArtifact, pipeline: PipelineVersion | None = None) -> dict:
        pipeline_label = f"{pipeline.name} {pipeline.version}" if pipeline is not None else str(row.pipeline_version_id)
        return {
            "id": row.id,
            "dataset_version_id": row.dataset_id,
            "dataset_version": row.dataset_version,
            "subject_id": row.subject_id,
            "subject": row.subject_code,
            "pipeline_version_id": row.pipeline_version_id,
            "pipeline": pipeline_label,
            "feature_set_version": row.feature_set_version,
            "feature_set_name": row.feature_set_version,
            "n_rows": row.n_rows,
            "checksum": row.checksum,
            "storage_path": row.storage_path,
            "created_at": _iso(row.created_at),
        }
