"""Copy lineage and audit rows that other services stored locally.

Those services also POST to this one, but only when DATASET_SERVICE_URL is set.
`runner.py` did not set it, so the explorer database stayed empty.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from dataset_service.db_utils.database import data_dir, db
from dataset_service.model.dataset import AuditEvent, LineageEdge

logger = logging.getLogger(__name__)

EdgeKey = tuple[str, str, str, str, str]


def import_local_reports() -> dict[str, int]:
    root = data_dir()
    experiments = _rows(root / "experiment.db", "SELECT * FROM experiments")
    models = _rows(
        root / "experiment.db",
        """
        SELECT mv.id, mv.version, mv.experiment_id, rm.name, rm.owner_user_id
        FROM model_versions mv
        JOIN registered_models rm ON rm.id = mv.model_id
        """,
    )
    pipelines = _rows(root / "feature.db", "SELECT id, owner_user_id, name, version FROM pipeline_versions")
    artifacts = _rows(
        root / "feature.db",
        "SELECT id, owner_user_id, subject_code FROM feature_artifacts",
    )
    datasets = _rows(root / "dataset.db", "SELECT id, name, version, owner_user_id FROM datasets")
    validations = _rows(
        root / "drift.db",
        "SELECT id, owner_user_id, model_version_id FROM validations",
    )
    labels = _labels(datasets, pipelines, experiments, artifacts, models, validations)
    owners = _owners(datasets, pipelines, experiments, artifacts, models, validations)

    edges: dict[EdgeKey, str] = {}
    _copy_edges(edges, owners, _rows(root / "experiment.db", "SELECT * FROM lineage_edges"))
    _copy_edges(edges, owners, _rows(root / "drift.db", "SELECT * FROM lineage_edges"))
    _edges_from_experiments(edges, experiments)
    _edges_from_models(edges, models)
    _edges_from_validations(edges, validations)

    new_edges = _store_edges(edges, labels)
    new_audits = _store_audits(root)
    if new_edges or new_audits:
        logger.info("Imported %s lineage edges and %s audit events into the dataset service", new_edges, new_audits)
    return {"edges": new_edges, "audits": new_audits}


def _copy_edges(edges: dict[EdgeKey, str], owners: dict[tuple[str, str], str], rows: list[sqlite3.Row]) -> None:
    for row in rows:
        parent = (str(row["parent_type"]), str(row["parent_id"]))
        child = (str(row["child_type"]), str(row["child_id"]))
        owner = owners.get(parent) or owners.get(child) or ""
        _add(edges, owner, parent[0], parent[1], child[0], child[1], row["relation"])


def _edges_from_experiments(edges: dict[EdgeKey, str], experiments: list[sqlite3.Row]) -> None:
    for row in experiments:
        owner = str(row["owner_user_id"] or "")
        dataset_id = str(row["dataset_id"])
        pipeline_id = str(row["pipeline_version_id"])
        schema_id = f"ds{dataset_id}"
        snapshot = f"ds{dataset_id}-p{pipeline_id}-{row['feature_set_version']}"
        _add(edges, owner, "dataset", dataset_id, "schema_mapping", schema_id, "mapped_by")
        _add(edges, owner, "schema_mapping", schema_id, "pipeline_version", pipeline_id, "preprocessed_by")
        _add(edges, owner, "pipeline_version", pipeline_id, "feature_set", snapshot, "derived_from")
        artifact_ids = _as_list(row["feature_artifact_ids"])
        if not artifact_ids:
            _add(edges, owner, "feature_set", snapshot, "experiment", row["id"], "derived_from")
            continue
        for artifact_id in artifact_ids:
            _add(edges, owner, "feature_set", snapshot, "feature_artifact", artifact_id, "derived_from")
            _add(edges, owner, "feature_artifact", artifact_id, "experiment", row["id"], "derived_from")


def _edges_from_models(edges: dict[EdgeKey, str], models: list[sqlite3.Row]) -> None:
    for row in models:
        _add(
            edges,
            str(row["owner_user_id"] or ""),
            "experiment",
            row["experiment_id"],
            "model_version",
            row["id"],
            "derived_from",
        )


def _edges_from_validations(edges: dict[EdgeKey, str], validations: list[sqlite3.Row]) -> None:
    for row in validations:
        _add(
            edges,
            str(row["owner_user_id"] or ""),
            "model_version",
            row["model_version_id"],
            "validation",
            row["id"],
            "derived_from",
        )


def _store_edges(edges: dict[EdgeKey, str], labels: dict[tuple[str, str], tuple[str, str]]) -> int:
    existing = {
        (row.owner_user_id, row.parent_type, row.parent_id, row.child_type, row.child_id): row
        for row in db.session.query(LineageEdge).all()
    }
    created = 0
    for key, relation in edges.items():
        owner, parent_type, parent_id, child_type, child_id = key
        parent_title, parent_href = labels.get((parent_type, parent_id), ("", ""))
        child_title, child_href = labels.get((child_type, child_id), ("", ""))
        row = existing.get(key)
        if row is None:
            db.session.add(
                LineageEdge(
                    owner_user_id=owner,
                    parent_type=parent_type,
                    parent_id=parent_id,
                    child_type=child_type,
                    child_id=child_id,
                    relation=relation or "derived_from",
                    parent_title=parent_title,
                    child_title=child_title,
                    parent_href=parent_href,
                    child_href=child_href,
                )
            )
            created += 1
            continue
        if relation and not row.relation:
            row.relation = relation
        if parent_title and not row.parent_title:
            row.parent_title = parent_title
        if child_title and not row.child_title:
            row.child_title = child_title
        if parent_href and not row.parent_href:
            row.parent_href = parent_href
        if child_href and not row.child_href:
            row.child_href = child_href
    db.session.commit()
    return created


def _store_audits(root: Path) -> int:
    seen = {
        (
            row.owner_user_id,
            _stamp(row.created_at),
            row.action,
            row.entity_type,
            row.entity_id,
        )
        for row in db.session.query(AuditEvent).all()
    }
    created = 0
    for path in (root / "experiment.db", root / "drift.db"):
        for row in _rows(path, "SELECT * FROM audit_events"):
            owner = str(row["owner_user_id"] or "")
            action = str(row["action"] or "")
            entity_type = str(row["entity_type"] or "")
            entity_id = str(row["entity_id"] or "")
            stamp = _stamp(row["created_at"])
            key = (owner, stamp, action, entity_type, entity_id)
            if not owner or not action or key in seen:
                continue
            seen.add(key)
            db.session.add(
                AuditEvent(
                    created_at=_as_datetime(row["created_at"]),
                    owner_user_id=owner,
                    action=action[:80],
                    entity_type=entity_type[:60],
                    entity_id=entity_id[:120],
                    metadata_json=_as_dict(row["metadata_json"]),
                )
            )
            created += 1
    db.session.commit()
    return created


def _labels(datasets, pipelines, experiments, artifacts, models, validations) -> dict[tuple[str, str], tuple[str, str]]:
    labels: dict[tuple[str, str], tuple[str, str]] = {}

    def put(kind: str, node_id, title: str, href: str) -> None:
        labels[(kind, str(node_id))] = (_clip(title), _clip(href))

    for row in datasets:
        put("dataset", row["id"], f"{row['name']} {row['version']}".strip(), f"/datasets/{row['id']}")
        put("schema_mapping", f"ds{row['id']}", row["version"] or "Schema mapping", f"/datasets/{row['id']}")
    for row in pipelines:
        put("pipeline_version", row["id"], f"{row['name']} {row['version']}".strip(), "/pipelines")
    for row in experiments:
        put("experiment", row["id"], row["name"] or f"Experiment {row['id']}", f"/experiments/{row['id']}")
        snapshot = f"ds{row['dataset_id']}-p{row['pipeline_version_id']}-{row['feature_set_version']}"
        put("feature_set", snapshot, f"Feature set {row['feature_set_version']}".strip(), "/features")
    for row in artifacts:
        put("feature_artifact", row["id"], f"features {row['subject_code'] or row['id']}", "/features")
    for row in models:
        put("model_version", row["id"], f"{row['name']} {row['version']}".strip(), "/models")
    for row in validations:
        put("validation", row["id"], f"Validation V{row['id']}", "/validation")
    return labels


def _owners(datasets, pipelines, experiments, artifacts, models, validations) -> dict[tuple[str, str], str]:
    owners: dict[tuple[str, str], str] = {}

    def put(kind: str, node_id, owner: str) -> None:
        if owner:
            owners[(kind, str(node_id))] = str(owner)

    for row in datasets:
        put("dataset", row["id"], row["owner_user_id"])
        put("schema_mapping", f"ds{row['id']}", row["owner_user_id"])
    for row in pipelines:
        put("pipeline_version", row["id"], row["owner_user_id"])
    for row in experiments:
        put("experiment", row["id"], row["owner_user_id"])
        snapshot = f"ds{row['dataset_id']}-p{row['pipeline_version_id']}-{row['feature_set_version']}"
        put("feature_set", snapshot, row["owner_user_id"])
    for row in artifacts:
        put("feature_artifact", row["id"], row["owner_user_id"])
    for row in models:
        put("model_version", row["id"], row["owner_user_id"])
    for row in validations:
        put("validation", row["id"], row["owner_user_id"])
    return owners


def _add(edges: dict[EdgeKey, str], owner: str, parent_type: str, parent_id, child_type: str, child_id, relation: str) -> None:
    if not str(owner or "").strip():
        return
    key = (str(owner), parent_type, str(parent_id), child_type, str(child_id))
    edges.setdefault(key, relation or "derived_from")


def _rows(path: Path, sql: str) -> list[sqlite3.Row]:
    if not path.exists():
        return []
    uri = f"{path.resolve().as_posix()}?mode=ro"
    try:
        connection = sqlite3.connect(f"file:{uri}", uri=True, timeout=30)
    except sqlite3.Error:
        logger.warning("Could not read %s", path, exc_info=True)
        return []
    connection.row_factory = sqlite3.Row
    try:
        return list(connection.execute(sql))
    except sqlite3.Error:
        logger.warning("Could not read %s", path, exc_info=True)
        return []
    finally:
        connection.close()


def _as_list(value) -> list:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _as_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value or "").strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _stamp(value) -> str:
    return _as_datetime(value).strftime("%Y-%m-%d %H:%M:%S")


def _clip(value: str) -> str:
    return str(value or "").strip()[:200]
