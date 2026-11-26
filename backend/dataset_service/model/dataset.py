from datetime import datetime, timezone

from dataset_service.db_utils.database import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Dataset(db.Model):
    __tablename__ = "datasets"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    version = db.Column(db.String(40), nullable=False, default="1.0.0")
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    drive_root_folder_id = db.Column(db.String(200), nullable=False)
    active_manifest_id = db.Column(db.Integer, nullable=True, index=True)
    status = db.Column(db.String(40), nullable=False, default="registered")
    registered_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_sync_at = db.Column(db.DateTime, nullable=True)
    raw_storage_path = db.Column(db.Text, nullable=False, default="")
    normalized_storage_path = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class ManifestSnapshot(db.Model):
    __tablename__ = "manifest_snapshots"

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    document_json = db.Column(db.JSON, nullable=False)
    spec_version = db.Column(db.String(40), nullable=False)
    content_hash = db.Column(db.String(64), nullable=False)
    uploaded_by = db.Column(db.String(64), nullable=True)
    validation_status = db.Column(db.String(40), nullable=False, default="valid")
    validation_result = db.Column(db.JSON, nullable=False)
    synchronization_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class DatasetSubject(db.Model):
    __tablename__ = "dataset_subjects"
    __table_args__ = (
        db.UniqueConstraint("dataset_id", "original_subject_id", name="uq_original_subject"),
        db.UniqueConstraint("dataset_id", "canonical_subject_id", name="uq_canonical_subject"),
    )

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    original_subject_id = db.Column(db.String(200), nullable=False)
    canonical_subject_id = db.Column(db.String(40), nullable=False)
    source_relative_path = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(40), nullable=False, default="pending")
    normalization_hash = db.Column(db.String(64), nullable=True)
    ingestion_status = db.Column(db.String(40), nullable=False, default="pending")
    error_stage = db.Column(db.String(40), nullable=True)
    error_message = db.Column(db.Text, nullable=False, default="")
    last_sync_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class DatasetFile(db.Model):
    __tablename__ = "dataset_files"
    __table_args__ = (db.UniqueConstraint("dataset_id", "drive_file_id", name="uq_drive_file"),)

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("dataset_subjects.id"), nullable=True, index=True)
    drive_file_id = db.Column(db.String(200), nullable=False)
    parent_drive_id = db.Column(db.String(200), nullable=True)
    relative_path = db.Column(db.Text, nullable=False, default="")
    filename = db.Column(db.String(400), nullable=False, default="")
    mime_type = db.Column(db.String(200), nullable=False, default="")
    size_bytes = db.Column(db.Integer, nullable=True)
    checksum = db.Column(db.String(64), nullable=True)
    sha256 = db.Column(db.String(64), nullable=True)
    remote_modified = db.Column(db.String(40), nullable=True)
    local_path = db.Column(db.Text, nullable=False, default="")
    download_status = db.Column(db.String(40), nullable=False, default="pending")
    is_folder = db.Column(db.Boolean, nullable=False, default=False)
    deleted = db.Column(db.Boolean, nullable=False, default=False)
    last_verified_at = db.Column(db.DateTime, nullable=True)


class DatasetSynchronization(db.Model):
    __tablename__ = "dataset_synchronizations"

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    sync_type = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(40), nullable=False, default="running")
    manifest_snapshot_id = db.Column(db.Integer, nullable=True)
    prior_status = db.Column(db.String(40), nullable=False, default="registered")
    total_files = db.Column(db.Integer, nullable=False, default=0)
    downloaded_files = db.Column(db.Integer, nullable=False, default=0)
    failed_files = db.Column(db.Integer, nullable=False, default=0)
    total_subjects = db.Column(db.Integer, nullable=False, default=0)
    processed_subjects = db.Column(db.Integer, nullable=False, default=0)
    failed_subjects = db.Column(db.Integer, nullable=False, default=0)
    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    completed_at = db.Column(db.DateTime, nullable=True)
    error_summary = db.Column(db.Text, nullable=False, default="")


class ProcessingCheckpoint(db.Model):
    __tablename__ = "processing_checkpoints"
    __table_args__ = (
        db.UniqueConstraint("dataset_id", "scope_key", "stage", name="uq_checkpoint_stage"),
    )

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    scope_key = db.Column(db.String(80), nullable=False)
    stage = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(40), nullable=False, default="pending")
    fingerprint = db.Column(db.String(64), nullable=False, default="")
    message = db.Column(db.Text, nullable=False, default="")
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class NormalizedSignal(db.Model):
    __tablename__ = "normalized_signals"

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("dataset_subjects.id"), nullable=False, index=True)
    signal_name = db.Column(db.String(200), nullable=False)
    file_name = db.Column(db.String(200), nullable=False)
    file_path = db.Column(db.Text, nullable=False)
    sampling_frequency = db.Column(db.Float, nullable=True)
    timestamp_column = db.Column(db.String(120), nullable=False, default="timestamp")
    value_column = db.Column(db.String(120), nullable=False, default="value")
    checksum = db.Column(db.String(64), nullable=False, default="")
    integrity_status = db.Column(db.String(40), nullable=False, default="OK")
    n_rows = db.Column(db.Integer, nullable=True)
    file_size = db.Column(db.Integer, nullable=False, default=0)


class QualityReport(db.Model):
    __tablename__ = "quality_reports"

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id"), nullable=False, index=True)
    owner_user_id = db.Column(db.String(64), nullable=False, default="", index=True)
    overall_score = db.Column(db.Float, nullable=False, default=0)
    status = db.Column(db.String(40), nullable=False, default="UNKNOWN")
    components_json = db.Column(db.JSON, nullable=False, default=dict)
    issues_json = db.Column(db.JSON, nullable=False, default=list)
    summary_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class LineageEdge(db.Model):
    """One derivation step reported by any service, scoped to the acting user."""

    __tablename__ = "lineage_edges"
    __table_args__ = (
        db.UniqueConstraint(
            "owner_user_id",
            "parent_type",
            "parent_id",
            "child_type",
            "child_id",
            name="uq_platform_lineage_edge",
        ),
        db.Index("ix_platform_lineage_parent", "owner_user_id", "parent_type", "parent_id"),
        db.Index("ix_platform_lineage_child", "owner_user_id", "child_type", "child_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, default="", index=True)
    parent_type = db.Column(db.String(60), nullable=False)
    parent_id = db.Column(db.String(120), nullable=False)
    child_type = db.Column(db.String(60), nullable=False)
    child_id = db.Column(db.String(120), nullable=False)
    relation = db.Column(db.String(60), nullable=False, default="derived_from")
    parent_title = db.Column(db.String(200), nullable=False, default="")
    child_title = db.Column(db.String(200), nullable=False, default="")
    parent_href = db.Column(db.String(200), nullable=False, default="")
    child_href = db.Column(db.String(200), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class AuditEvent(db.Model):
    """Platform audit log. Other services post their actions here."""

    __tablename__ = "audit_events"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    owner_user_id = db.Column(db.String(64), nullable=False, default="", index=True)
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(60), nullable=False, default="")
    entity_id = db.Column(db.String(120), nullable=False, default="")
    metadata_json = db.Column(db.JSON, nullable=False, default=dict)
