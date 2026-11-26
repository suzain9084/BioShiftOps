"""Lineage edges and audit events for the whole platform.

Feature and experiment services post here. Dashboard counts read the same tables.
"""

from __future__ import annotations

import time

from dataset_service.db_utils.database import db
from dataset_service.model.dataset import AuditEvent, Dataset, DatasetSubject, LineageEdge, utcnow
from dataset_service.service.errors import DatasetError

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

_DEFAULT_HREF = {
    "dataset": "/datasets",
    "dataset_version": "/datasets",
    "pipeline_version": "/pipelines",
    "feature_set": "/features",
    "feature_artifact": "/features",
    "experiment": "/experiments",
    "model_version": "/models",
    "validation": "/validation",
}

_LABELS = {
    "dataset": "dataset",
    "dataset_version": "dataset",
    "pipeline_version": "pipeline",
    "feature_set": "feature set",
    "feature_artifact": "features",
    "experiment": "experiment",
    "model_version": "model",
    "validation": "validation",
}


def record_audit(owner: str, action: str, entity_type: str, entity_id, metadata: dict | None = None) -> AuditEvent:
    label = str(action or "").strip()
    if not label:
        raise DatasetError("action is required.")
    if len(label) > 80:
        raise DatasetError("action must be 80 characters or fewer.")
    kind = str(entity_type or "").strip()
    if not kind:
        raise DatasetError("entity_type is required.")
    if metadata is not None and not isinstance(metadata, dict):
        raise DatasetError("metadata must be an object.")
    row = AuditEvent(
        created_at=utcnow(),
        owner_user_id=str(owner or ""),
        action=label,
        entity_type=kind[:60],
        entity_id=str(entity_id if entity_id is not None else "")[:120],
        metadata_json=metadata or {},
    )
    db.session.add(row)
    db.session.commit()
    db.session.refresh(row)
    return row


def list_audits(owner: str, limit: int = 300) -> list[AuditEvent]:
    capped = max(1, min(int(limit), 300))
    return (
        db.session.query(AuditEvent)
        .filter_by(owner_user_id=str(owner or ""))
        .order_by(AuditEvent.id.desc())
        .limit(capped)
        .all()
    )


def record_edge(owner: str, payload: dict) -> tuple[LineageEdge, bool]:
    parent_type = _required_token(payload, "parent_type")
    child_type = _required_token(payload, "child_type")
    parent_id = _required_id(payload, "parent_id")
    child_id = _required_id(payload, "child_id")
    relation = str(payload.get("relation") or "derived_from").strip() or "derived_from"
    if len(relation) > 60:
        raise DatasetError("relation must be 60 characters or fewer.")
    owner_id = str(owner or "")
    existing = (
        db.session.query(LineageEdge)
        .filter_by(
            owner_user_id=owner_id,
            parent_type=parent_type,
            parent_id=parent_id,
            child_type=child_type,
            child_id=child_id,
        )
        .one_or_none()
    )
    created = existing is None
    row = existing or LineageEdge(
        owner_user_id=owner_id,
        parent_type=parent_type,
        parent_id=parent_id,
        child_type=child_type,
        child_id=child_id,
        relation=relation,
    )
    row.relation = relation
    for field in ("parent_title", "child_title", "parent_href", "child_href"):
        value = str(payload.get(field) or "").strip()
        if value:
            setattr(row, field, value[:200])
    if created:
        db.session.add(row)
    db.session.commit()
    db.session.refresh(row)
    return row, created


def lineage_graph(owner: str, entity_type: str, entity_id: str) -> dict:
    kind = str(entity_type or "").strip()
    node_id = str(entity_id or "").strip()
    if not kind or not node_id:
        raise DatasetError("entity_type and entity_id are required.")
    edges = _component(owner, kind, node_id)
    titles, hrefs = _labels(edges)
    nodes = {(kind, node_id)}
    for edge in edges:
        nodes.add((edge.parent_type, edge.parent_id))
        nodes.add((edge.child_type, edge.child_id))
    ordered = _topo(nodes, edges)
    return {
        "nodes": [_node(item, titles, hrefs) for item in ordered],
        "links": [
            {
                "parent": f"{edge.parent_type}:{edge.parent_id}",
                "child": f"{edge.child_type}:{edge.child_id}",
                "relation": edge.relation,
            }
            for edge in edges
        ],
    }


def affected(owner: str, entity_type: str, entity_id: str) -> dict:
    kind = str(entity_type or "").strip()
    node_id = str(entity_id or "").strip()
    if not kind or not node_id:
        raise DatasetError("entity_type and entity_id are required.")
    grouped = {"experiment": [], "model_version": [], "validation": [], "other": []}
    titles, hrefs = _labels(_owned_edges(owner))
    seen = {(kind, node_id)}
    queue = [(kind, node_id)]
    while queue:
        parent_type, parent_id = queue.pop(0)
        children = (
            db.session.query(LineageEdge)
            .filter_by(owner_user_id=str(owner or ""), parent_type=parent_type, parent_id=parent_id)
            .order_by(LineageEdge.id.asc())
            .all()
        )
        for edge in children:
            child = (edge.child_type, edge.child_id)
            if child in seen:
                continue
            seen.add(child)
            bucket = edge.child_type if edge.child_type in grouped else "other"
            grouped[bucket].append(_node(child, titles, hrefs))
            queue.append(child)
    return grouped


def dashboard(owner: str) -> dict:
    started = time.perf_counter()
    owner_id = str(owner or "")
    datasets = db.session.query(Dataset).filter_by(owner_user_id=owner_id).count()
    processed = (
        db.session.query(DatasetSubject)
        .join(Dataset, Dataset.id == DatasetSubject.dataset_id)
        .filter(Dataset.owner_user_id == owner_id, DatasetSubject.status == "ingested")
        .count()
    )
    recent = (
        db.session.query(AuditEvent)
        .filter_by(owner_user_id=owner_id)
        .order_by(AuditEvent.id.desc())
        .limit(8)
        .all()
    )
    elapsed = (time.perf_counter() - started) * 1000
    return {
        "datasets": datasets,
        "processed_subjects": processed,
        "recent_audits": [audit_dict(event) for event in recent],
        "dashboard_query_ms": elapsed,
    }


def audit_dict(event: AuditEvent) -> dict:
    return {
        "id": event.id,
        "created_at": event.created_at.isoformat() if event.created_at is not None else None,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "action": event.action,
        "metadata": event.metadata_json or {},
    }


def _required_token(payload: dict, field: str) -> str:
    value = str(payload.get(field) or "").strip()
    if not value:
        raise DatasetError(f"{field} is required.")
    if len(value) > 60:
        raise DatasetError(f"{field} must be 60 characters or fewer.")
    return value


def _required_id(payload: dict, field: str) -> str:
    if payload.get(field) in (None, ""):
        raise DatasetError(f"{field} is required.")
    value = str(payload.get(field)).strip()
    if not value:
        raise DatasetError(f"{field} is required.")
    if len(value) > 120:
        raise DatasetError(f"{field} must be 120 characters or fewer.")
    return value


def _owned_edges(owner: str) -> list[LineageEdge]:
    return db.session.query(LineageEdge).filter_by(owner_user_id=str(owner or "")).all()


def _component(owner: str, entity_type: str, entity_id: str) -> list[LineageEdge]:
    start = (entity_type, entity_id)
    seen = {start}
    queue = [start]
    found: list[LineageEdge] = []
    seen_ids: set[int] = set()
    while queue:
        kind, node_id = queue.pop(0)
        rows = (
            db.session.query(LineageEdge)
            .filter(LineageEdge.owner_user_id == str(owner or ""))
            .filter(
                ((LineageEdge.parent_type == kind) & (LineageEdge.parent_id == node_id))
                | ((LineageEdge.child_type == kind) & (LineageEdge.child_id == node_id))
            )
            .all()
        )
        for edge in rows:
            if edge.id in seen_ids:
                continue
            seen_ids.add(edge.id)
            found.append(edge)
            for node in ((edge.parent_type, edge.parent_id), (edge.child_type, edge.child_id)):
                if node not in seen:
                    seen.add(node)
                    queue.append(node)
    return found


def _labels(edges: list[LineageEdge]) -> tuple[dict, dict]:
    titles = {}
    hrefs = {}
    for edge in edges:
        if edge.parent_title:
            titles[(edge.parent_type, edge.parent_id)] = edge.parent_title
        if edge.child_title:
            titles[(edge.child_type, edge.child_id)] = edge.child_title
        if edge.parent_href:
            hrefs[(edge.parent_type, edge.parent_id)] = edge.parent_href
        if edge.child_href:
            hrefs[(edge.child_type, edge.child_id)] = edge.child_href
    return titles, hrefs


def _node(item: tuple[str, str], titles: dict, hrefs: dict) -> dict:
    kind, node_id = item
    title = titles.get(item) or f"{_LABELS.get(kind, kind)} {node_id}"
    href = hrefs.get(item) or _DEFAULT_HREF.get(kind, "/")
    if kind == "dataset" and href == "/datasets":
        href = f"/datasets/{node_id}"
    if kind == "experiment" and href == "/experiments":
        href = f"/experiments/{node_id}"
    return {"type": kind, "id": node_id, "title": title, "href": href}


def _topo(nodes: set[tuple[str, str]], edges: list[LineageEdge]) -> list[tuple[str, str]]:
    incoming = {node: 0 for node in nodes}
    children: dict[tuple[str, str], list[tuple[str, str]]] = {node: [] for node in nodes}
    for edge in edges:
        parent = (edge.parent_type, edge.parent_id)
        child = (edge.child_type, edge.child_id)
        if parent not in incoming or child not in incoming or parent == child:
            continue
        children[parent].append(child)
        incoming[child] += 1
    ready = [node for node, count in incoming.items() if count == 0]
    ready.sort(key=_rank)
    ordered = []
    while ready:
        node = ready.pop(0)
        ordered.append(node)
        for child in children[node]:
            incoming[child] -= 1
            if incoming[child] == 0:
                ready.append(child)
        ready.sort(key=_rank)
    if len(ordered) < len(nodes):
        rest = [node for node in nodes if node not in set(ordered)]
        rest.sort(key=_rank)
        ordered.extend(rest)
    return ordered


def _rank(node: tuple[str, str]) -> tuple:
    return (_NODE_ORDER.get(node[0], 9), node[1])
