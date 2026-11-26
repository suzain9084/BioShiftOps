from datetime import datetime, timezone

from experiment_service.db_utils.database import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Experiment(db.Model):
    __tablename__ = "experiments"

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False, default="")
    dataset_id = db.Column(db.Integer, nullable=False, index=True)
    dataset_version = db.Column(db.String(40), nullable=False, default="")
    pipeline_version_id = db.Column(db.Integer, nullable=False)
    pipeline_hash = db.Column(db.String(64), nullable=False, default="")
    feature_set_version = db.Column(db.String(80), nullable=False, default="")
    feature_checksum = db.Column(db.String(64), nullable=False, default="")
    feature_artifact_ids = db.Column(db.JSON, nullable=False, default=list)
    model_type = db.Column(db.String(80), nullable=False)
    hyperparameters_json = db.Column(db.JSON, nullable=False, default=dict)
    split_strategy = db.Column(db.String(80), nullable=False, default="group_kfold")
    n_splits = db.Column(db.Integer, nullable=False, default=4)
    group_by = db.Column(db.String(40), nullable=False, default="participant")
    seed = db.Column(db.Integer, nullable=False, default=42)
    status = db.Column(db.String(40), nullable=False, default="QUEUED", index=True)
    config_hash = db.Column(db.String(64), nullable=False, default="")
    artifact_path = db.Column(db.Text, nullable=False, default="")
    summary_json = db.Column(db.JSON, nullable=False, default=dict)
    error_message = db.Column(db.Text, nullable=False, default="")
    source_experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)


class ExperimentMetric(db.Model):
    __tablename__ = "experiment_metrics"

    id = db.Column(db.Integer, primary_key=True)
    experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id"), nullable=False, index=True)
    metric_name = db.Column(db.String(80), nullable=False)
    metric_value = db.Column(db.Float, nullable=True)
    split_index = db.Column(db.Integer, nullable=True)


class ExperimentLog(db.Model):
    __tablename__ = "experiment_logs"

    id = db.Column(db.Integer, primary_key=True)
    experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    level = db.Column(db.String(20), nullable=False, default="INFO")
    message = db.Column(db.Text, nullable=False, default="")


class Job(db.Model):
    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    job_type = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(40), nullable=False, default="QUEUED", index=True)
    experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id"), nullable=True, index=True)
    payload_json = db.Column(db.JSON, nullable=False, default=dict)
    result_json = db.Column(db.JSON, nullable=False, default=dict)
    error_message = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)


class RegisteredModel(db.Model):
    __tablename__ = "registered_models"
    __table_args__ = (db.UniqueConstraint("owner_user_id", "name", name="uq_registered_model_name"),)

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    versions = db.relationship("ModelVersion", back_populates="model", cascade="all, delete-orphan")


class ModelVersion(db.Model):
    __tablename__ = "model_versions"
    __table_args__ = (db.UniqueConstraint("model_id", "version", name="uq_model_version"),)

    id = db.Column(db.Integer, primary_key=True)
    model_id = db.Column(db.Integer, db.ForeignKey("registered_models.id"), nullable=False, index=True)
    version = db.Column(db.String(40), nullable=False)
    experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id"), nullable=False, index=True)
    dataset_id = db.Column(db.Integer, nullable=False)
    dataset_version = db.Column(db.String(40), nullable=False, default="")
    pipeline_version_id = db.Column(db.Integer, nullable=False)
    pipeline_hash = db.Column(db.String(64), nullable=False, default="")
    feature_set_version = db.Column(db.String(80), nullable=False, default="")
    feature_checksum = db.Column(db.String(64), nullable=False, default="")
    feature_artifact_ids = db.Column(db.JSON, nullable=False, default=list)
    metrics_json = db.Column(db.JSON, nullable=False, default=dict)
    artifact_path = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(40), nullable=False, default="EXPERIMENTAL")
    size_bytes = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    model = db.relationship("RegisteredModel", back_populates="versions", lazy="joined")


class LineageEdge(db.Model):
    __tablename__ = "lineage_edges"
    __table_args__ = (
        db.Index("ix_experiment_lineage_parent", "parent_type", "parent_id"),
        db.Index("ix_experiment_lineage_child", "child_type", "child_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    parent_type = db.Column(db.String(60), nullable=False)
    parent_id = db.Column(db.String(80), nullable=False)
    child_type = db.Column(db.String(60), nullable=False)
    child_id = db.Column(db.String(80), nullable=False)
    relation = db.Column(db.String(60), nullable=False, default="derived_from")


class AuditEvent(db.Model):
    __tablename__ = "audit_events"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    owner_user_id = db.Column(db.String(64), nullable=False, default="", index=True)
    entity_type = db.Column(db.String(60), nullable=False, default="")
    entity_id = db.Column(db.String(80), nullable=False, default="")
    action = db.Column(db.String(80), nullable=False)
    metadata_json = db.Column(db.JSON, nullable=False, default=dict)
