"""Audit events and the chain from features to an experiment to a model."""

from __future__ import annotations

from experiment_service.db_utils.database import db
from experiment_service.model.experiment import (
    AuditEvent,
    Experiment,
    LineageEdge,
    ModelVersion,
    utcnow,
)
from experiment_service.service.report import report_audit, report_lineage

_NODE_ORDER = {
    "dataset": 0,
    "dataset_version": 0,
    "schema_mapping": 1,
    "pipeline_version": 2,
    "feature_set": 3,
    "feature_artifact": 4,
    "experiment": 5,
    "model_version": 6,
    "validation": 7,
}


def audit(owner: str, action: str, entity_type: str, entity_id, metadata: dict | None = None) -> None:
    db.session.add(
        AuditEvent(
            created_at=utcnow(),
            owner_user_id=str(owner or ""),
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            metadata_json=metadata or {},
        )
    )
    report_audit(owner, action, entity_type, entity_id, metadata)


def link(parent_type: str, parent_id, child_type: str, child_id, relation: str = "derived_from") -> None:
    parent = str(parent_id)
    child = str(child_id)
    exists = (
        db.session.query(LineageEdge)
        .filter_by(parent_type=parent_type, parent_id=parent, child_type=child_type, child_id=child)
        .first()
    )
    if exists is None:
        db.session.add(
            LineageEdge(
                parent_type=parent_type,
                parent_id=parent,
                child_type=child_type,
                child_id=child,
                relation=relation,
            )
        )


def link_features(experiment: Experiment) -> None:
    snapshot_id = f"ds{experiment.dataset_id}-p{experiment.pipeline_version_id}-{experiment.feature_set_version}"
    schema_id = f"ds{experiment.dataset_id}"
    link("dataset", experiment.dataset_id, "schema_mapping", schema_id, "mapped_by")
    link("schema_mapping", schema_id, "pipeline_version", experiment.pipeline_version_id, "preprocessed_by")
    link("pipeline_version", experiment.pipeline_version_id, "feature_set", snapshot_id)
    artifact_ids = list(experiment.feature_artifact_ids or [])
    if not artifact_ids:
        link("feature_set", snapshot_id, "experiment", experiment.id)
    else:
        for artifact_id in artifact_ids:
            link("feature_set", snapshot_id, "feature_artifact", artifact_id)
            link("feature_artifact", artifact_id, "experiment", experiment.id)
    _report_feature_links(experiment, snapshot_id, schema_id, artifact_ids)


def link_model(experiment_id: int, model_version_id: int) -> None:
    link("experiment", experiment_id, "model_version", model_version_id)
    experiment = db.session.get(Experiment, int(experiment_id))
    model = db.session.get(ModelVersion, int(model_version_id))
    owner = experiment.owner_user_id if experiment is not None else ""
    child_title = ""
    if model is not None and model.model is not None:
        child_title = f"{model.model.name} {model.version}"
    report_lineage(
        owner,
        "experiment",
        experiment_id,
        "model_version",
        model_version_id,
        parent_title=experiment.name if experiment is not None else "",
        child_title=child_title,
        parent_href=f"/experiments/{experiment_id}",
        child_href="/models",
    )


def _report_feature_links(experiment: Experiment, snapshot_id: str, schema_id: str, artifact_ids: list) -> None:
    owner = experiment.owner_user_id
    feature_title = f"Feature set {experiment.feature_set_version}".strip()
    dataset_title = f"Dataset {experiment.dataset_version or experiment.dataset_id}".strip()
    schema_title = f"Schema mapping {experiment.dataset_version}".strip()
    report_lineage(
        owner,
        "dataset",
        experiment.dataset_id,
        "schema_mapping",
        schema_id,
        "mapped_by",
        parent_title=dataset_title,
        child_title=schema_title,
        parent_href=f"/datasets/{experiment.dataset_id}",
        child_href=f"/datasets/{experiment.dataset_id}",
    )
    report_lineage(
        owner,
        "schema_mapping",
        schema_id,
        "pipeline_version",
        experiment.pipeline_version_id,
        "preprocessed_by",
        parent_title=schema_title,
        child_title=f"Pipeline {experiment.pipeline_version_id}",
        parent_href=f"/datasets/{experiment.dataset_id}",
        child_href="/pipelines",
    )
    report_lineage(
        owner,
        "pipeline_version",
        experiment.pipeline_version_id,
        "feature_set",
        snapshot_id,
        parent_title=f"Pipeline {experiment.pipeline_version_id}",
        child_title=feature_title,
        parent_href="/pipelines",
        child_href="/features",
    )
    if not artifact_ids:
        report_lineage(
            owner,
            "feature_set",
            snapshot_id,
            "experiment",
            experiment.id,
            parent_title=feature_title,
            child_title=experiment.name,
            parent_href="/features",
            child_href=f"/experiments/{experiment.id}",
        )
        return
    for artifact_id in artifact_ids:
        report_lineage(
            owner,
            "feature_set",
            snapshot_id,
            "feature_artifact",
            artifact_id,
            parent_title=feature_title,
            child_title=f"features {artifact_id}",
            parent_href="/features",
            child_href="/features",
        )
        report_lineage(
            owner,
            "feature_artifact",
            artifact_id,
            "experiment",
            experiment.id,
            parent_title=f"features {artifact_id}",
            child_title=experiment.name,
            parent_href="/features",
            child_href=f"/experiments/{experiment.id}",
        )


def connected_graph(entity_type: str, entity_id) -> dict:
    start = (entity_type, str(entity_id))
    nodes = {start}
    edges: list[LineageEdge] = []
    seen_edge_ids: set[int] = set()
    queue = [start]
    while queue:
        kind, node_id = queue.pop(0)
        found = (
            db.session.query(LineageEdge)
            .filter(((LineageEdge.parent_type == kind) & (LineageEdge.parent_id == node_id)) | ((LineageEdge.child_type == kind) & (LineageEdge.child_id == node_id)))
            .all()
        )
        for edge in found:
            if edge.id in seen_edge_ids:
                continue
            seen_edge_ids.add(edge.id)
            edges.append(edge)
            for node in ((edge.parent_type, edge.parent_id), (edge.child_type, edge.child_id)):
                if node not in nodes:
                    nodes.add(node)
                    queue.append(node)
    node_rows = [
        {"id": f"{kind}:{node_id}", "type": kind, "entity_id": node_id, "label": _label(kind, node_id)}
        for kind, node_id in nodes
    ]
    node_rows.sort(key=lambda row: (_NODE_ORDER.get(row["type"], 9), row["entity_id"]))
    links = [
        {
            "parent": f"{edge.parent_type}:{edge.parent_id}",
            "child": f"{edge.child_type}:{edge.child_id}",
            "relation": edge.relation,
        }
        for edge in edges
    ]
    links.sort(key=lambda row: (row["parent"], row["child"]))
    return {"nodes": node_rows, "links": links}


def _label(kind: str, entity_id: str) -> str:
    if kind == "experiment":
        row = db.session.get(Experiment, _maybe_int(entity_id))
        if row is not None and row.name:
            return row.name
    if kind == "model_version":
        row = db.session.get(ModelVersion, _maybe_int(entity_id))
        if row is not None and row.model is not None:
            return f"{row.model.name} {row.version}"
    names = {
        "pipeline_version": "pipeline",
        "feature_set": "feature set",
        "feature_artifact": "features",
        "experiment": "experiment",
        "model_version": "model",
    }
    return f"{names.get(kind, kind)} {entity_id}"


def _maybe_int(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1
