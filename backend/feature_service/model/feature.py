from datetime import datetime, timezone

from feature_service.db_utils.database import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PipelineVersion(db.Model):
    __tablename__ = "pipeline_versions"
    __table_args__ = (db.UniqueConstraint("owner_user_id", "name", "version", name="uq_feature_pipeline"),)

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    version = db.Column(db.String(40), nullable=False)
    config_json = db.Column(db.JSON, nullable=False)
    code_version = db.Column(db.String(40), nullable=False, default="")
    pipeline_hash = db.Column(db.String(64), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class FeatureArtifact(db.Model):
    __tablename__ = "feature_artifacts"
    __table_args__ = (
        db.UniqueConstraint(
            "dataset_id",
            "subject_id",
            "pipeline_version_id",
            "feature_set_version",
            name="uq_feature_artifact",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.String(64), nullable=False, index=True)
    dataset_id = db.Column(db.Integer, nullable=False, index=True)
    dataset_version = db.Column(db.String(40), nullable=False, default="")
    subject_id = db.Column(db.Integer, nullable=False)
    subject_code = db.Column(db.String(80), nullable=False, default="")
    pipeline_version_id = db.Column(db.Integer, db.ForeignKey("pipeline_versions.id"), nullable=False)
    feature_set_version = db.Column(db.String(80), nullable=False)
    storage_path = db.Column(db.Text, nullable=False, default="")
    checksum = db.Column(db.String(64), nullable=False, default="")
    n_rows = db.Column(db.Integer, nullable=False, default=0)
    columns_json = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
