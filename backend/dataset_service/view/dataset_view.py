from dataset_service.db_utils.database import db
from dataset_service.model.dataset import (
    DatasetFile,
    DatasetSubject,
    DatasetSynchronization,
    NormalizedSignal,
    QualityReport,
)


def _iso(value):
    return value.isoformat() if value is not None else None


class DatasetView:
    @staticmethod
    def dataset(dataset) -> dict:
        subjects = (
            db.session.query(DatasetSubject)
            .filter_by(dataset_id=dataset.id)
            .order_by(DatasetSubject.canonical_subject_id.asc())
            .all()
        )
        files = db.session.query(DatasetFile).filter_by(dataset_id=dataset.id).all()
        manifest = None
        if dataset.active_manifest_id:
            from dataset_service.model.dataset import ManifestSnapshot

            manifest = db.session.get(ManifestSnapshot, dataset.active_manifest_id)
        latest = (
            db.session.query(DatasetSynchronization)
            .filter_by(dataset_id=dataset.id)
            .order_by(DatasetSynchronization.id.desc())
            .first()
        )
        active = [row for row in subjects if row.status != "removed"]
        preview = []
        if manifest is not None and isinstance(manifest.validation_result, dict):
            preview = manifest.validation_result.get("subjects") or []
        downloaded = [
            row for row in files if not row.is_folder and not row.deleted and row.download_status == "verified"
        ]
        attention = []
        for row in active:
            if row.status == "failed" and row.error_message:
                attention.append(
                    {
                        "canonical_subject_id": row.canonical_subject_id,
                        "original_subject_id": row.original_subject_id,
                        "stage": row.error_stage,
                        "message": row.error_message,
                    }
                )
        if latest is not None and latest.error_summary:
            attention.append({"canonical_subject_id": None, "stage": "sync", "message": latest.error_summary})
        quality = (
            db.session.query(QualityReport)
            .filter_by(dataset_id=dataset.id)
            .order_by(QualityReport.id.desc())
            .first()
        )
        return {
            "id": dataset.id,
            "name": dataset.name,
            "description": dataset.description,
            "version": dataset.version,
            "owner_user_id": dataset.owner_user_id,
            "drive_root_folder_id": dataset.drive_root_folder_id,
            "status": dataset.status,
            "manifest_status": manifest.validation_status if manifest is not None else None,
            "manifest_version": manifest.spec_version if manifest is not None else None,
            "manifest_hash": manifest.content_hash if manifest is not None else None,
            "registered_at": _iso(dataset.registered_at),
            "last_sync_at": _iso(dataset.last_sync_at),
            "created_at": _iso(dataset.created_at),
            "updated_at": _iso(dataset.updated_at),
            "raw_storage_path": dataset.raw_storage_path,
            "normalized_storage_path": dataset.normalized_storage_path,
            "subjects_discovered": len(active) if subjects else len(preview),
            "subjects_normalized": sum(1 for row in active if row.status in {"normalized", "ingesting", "ingested"}),
            "subjects_ingested": sum(1 for row in active if row.status == "ingested"),
            "subjects_failed": sum(1 for row in active if row.status == "failed"),
            "files_downloaded": len(downloaded),
            "attention": attention,
            "latest_sync": DatasetView.sync(latest) if latest is not None else None,
            "quality_status": quality.status if quality is not None else None,
            "quality_score": quality.overall_score if quality is not None else None,
        }

    @staticmethod
    def manifest(snapshot) -> dict:
        return {
            "id": snapshot.id,
            "dataset_id": snapshot.dataset_id,
            "manifest_version": snapshot.spec_version,
            "content_hash": snapshot.content_hash,
            "validation_status": snapshot.validation_status,
            "validation_result": snapshot.validation_result,
            "document": snapshot.document_json,
            "created_at": _iso(snapshot.created_at),
        }

    @staticmethod
    def subject(row, aliases: dict | None = None) -> dict:
        signals = (
            db.session.query(NormalizedSignal)
            .filter_by(subject_id=row.id)
            .order_by(NormalizedSignal.signal_name.asc())
            .all()
        )
        return {
            "id": row.id,
            "original_subject_id": row.original_subject_id,
            "canonical_subject_id": row.canonical_subject_id,
            "source_relative_path": row.source_relative_path,
            "status": row.status,
            "ingestion_status": row.ingestion_status,
            "error_stage": row.error_stage,
            "error_message": row.error_message,
            "last_sync_at": _iso(row.last_sync_at),
            "signals": [DatasetView.normalized_signal(item, aliases) for item in signals],
        }

    @staticmethod
    def normalized_signal(row, aliases: dict | None = None) -> dict:
        from dataset_service.service.signals import channel_count

        lookup = aliases or {}
        return {
            "id": row.id,
            "signal_name": row.signal_name,
            "canonical_name": lookup.get(str(row.signal_name).lower(), ""),
            "file_name": row.file_name,
            "file_path": row.file_path,
            "sampling_frequency": row.sampling_frequency,
            "checksum": row.checksum,
            "integrity_status": row.integrity_status,
            "n_rows": row.n_rows,
            "file_size": row.file_size,
            "channel_count": channel_count(row.value_column),
        }

    @staticmethod
    def remote_file(row) -> dict:
        return {
            "id": row.id,
            "subject_id": row.subject_id,
            "drive_file_id": row.drive_file_id,
            "relative_path": row.relative_path,
            "filename": row.filename,
            "mime_type": row.mime_type,
            "size_bytes": row.size_bytes,
            "checksum": row.checksum,
            "download_status": row.download_status,
            "is_folder": row.is_folder,
            "deleted": row.deleted,
            "local_path": row.local_path,
        }

    @staticmethod
    def sync(row) -> dict:
        if row is None:
            return None
        return {
            "id": row.id,
            "sync_type": row.sync_type,
            "status": row.status,
            "total_files": row.total_files,
            "downloaded_files": row.downloaded_files,
            "failed_files": row.failed_files,
            "total_subjects": row.total_subjects,
            "processed_subjects": row.processed_subjects,
            "failed_subjects": row.failed_subjects,
            "error_summary": row.error_summary,
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
        }

    @staticmethod
    def quality(report) -> dict:
        return {
            "id": report.id,
            "dataset_id": report.dataset_id,
            "overall_score": report.overall_score,
            "status": report.status,
            "components": report.components_json or {},
            "issues": report.issues_json or [],
            "summary": report.summary_json or {},
            "created_at": _iso(report.created_at),
        }
