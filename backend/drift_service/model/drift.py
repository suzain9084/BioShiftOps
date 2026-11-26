from datetime import datetime, timezone

from drift_service.db_utils.database import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DriftRun(db.Model):
    __tablename__ = "drift_runs"

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    reference_dataset_version_id = db.Column(db.Integer, nullable=False, index=True)
    target_dataset_version_id = db.Column(db.Integer, nullable=True, index=True)
    pipeline_version_id = db.Column(db.Integer, nullable=False)
    model_version_id = db.Column(db.Integer, nullable=True, index=True)
    scenario_name = db.Column(db.String(80), nullable=False, default="cross_dataset")
    overall_score = db.Column(db.Float, nullable=True)
    risk_score = db.Column(db.Float, nullable=True)
    risk_label = db.Column(db.String(40), nullable=False, default="")
    summary_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class DriftMetric(db.Model):
    __tablename__ = "drift_metrics"

    id = db.Column(db.Integer, primary_key=True)
    drift_run_id = db.Column(db.Integer, db.ForeignKey("drift_runs.id"), nullable=False, index=True)
    level = db.Column(db.String(40), nullable=False)
    feature_name = db.Column(db.String(160), nullable=False, default="")
    ks = db.Column(db.Float, nullable=True)
    psi = db.Column(db.Float, nullable=True)
    js_divergence = db.Column(db.Float, nullable=True)
    wasserstein = db.Column(db.Float, nullable=True)
    score = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(40), nullable=False, default="")
    details_json = db.Column(db.JSON, nullable=False, default=dict)


class ValidationRun(db.Model):
    __tablename__ = "validations"

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    model_version_id = db.Column(db.Integer, nullable=False, index=True)
    reference_dataset_version_id = db.Column(db.Integer, nullable=False)
    target_dataset_version_id = db.Column(db.Integer, nullable=False)
    drift_run_id = db.Column(db.Integer, db.ForeignKey("drift_runs.id"), nullable=True)
    schema_status = db.Column(db.String(40), nullable=False, default="")
    quality_status = db.Column(db.String(40), nullable=False, default="")
    reference_f1 = db.Column(db.Float, nullable=True)
    target_f1 = db.Column(db.Float, nullable=True)
    performance_drop = db.Column(db.Float, nullable=True)
    risk_score = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(40), nullable=False, default="")
    report_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class AuditEvent(db.Model):
    __tablename__ = "audit_events"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    owner_user_id = db.Column(db.String(64), nullable=False, default="", index=True)
    entity_type = db.Column(db.String(60), nullable=False, default="")
    entity_id = db.Column(db.String(80), nullable=False, default="")
    action = db.Column(db.String(80), nullable=False)
    metadata_json = db.Column(db.JSON, nullable=False, default=dict)


class LineageEdge(db.Model):
    __tablename__ = "lineage_edges"
    __table_args__ = (
        db.Index("ix_drift_lineage_parent", "parent_type", "parent_id"),
        db.Index("ix_drift_lineage_child", "child_type", "child_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    parent_type = db.Column(db.String(60), nullable=False)
    parent_id = db.Column(db.String(80), nullable=False)
    child_type = db.Column(db.String(60), nullable=False)
    child_id = db.Column(db.String(80), nullable=False)
    relation = db.Column(db.String(60), nullable=False, default="derived_from")
