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
    "schema_mapping": "/datasets",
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
    "schema_mapping": "schema mapping",
    "pipeline_version": "pipeline",
    "feature_set": "feature set",
    "feature_artifact": "features",
    "experiment": "experiment",
    "model_version": "model",
    "validation": "validation",
}

# The explorer draws one chain. Per-subject feature files and drift runs stay
# in the stored edges, but they are not stages of Lineage(M).
_CHAIN_HIDDEN = {"feature_artifact", "drift_run"}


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
    view_nodes, view_edges = _formal_chain((kind, node_id), edges, titles, hrefs)
    ordered = _topo(view_nodes, view_edges)
    return {
        "nodes": [_node(item, titles, hrefs) for item in ordered],
        "links": [
            {
                "parent": f"{edge.parent_type}:{edge.parent_id}",
                "child": f"{edge.child_type}:{edge.child_id}",
                "relation": edge.relation,
            }
            for edge in view_edges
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
    if kind == "validation" and item not in titles:
        title = f"Validation V{node_id}"
    else:
        title = titles.get(item) or f"{_LABELS.get(kind, kind)} {node_id}"
    href = hrefs.get(item) or _DEFAULT_HREF.get(kind, "/")
    if kind in {"dataset", "dataset_version", "schema_mapping"} and href == "/datasets":
        dataset_id = node_id[2:] if kind == "schema_mapping" and node_id.startswith("ds") else node_id
        href = f"/datasets/{dataset_id}"
    if kind == "experiment" and href == "/experiments":
        href = f"/experiments/{node_id}"
    return {"type": kind, "id": node_id, "title": title, "href": href}


class _ViewEdge:
    def __init__(self, parent: tuple[str, str], child: tuple[str, str], relation: str) -> None:
        self.parent_type, self.parent_id = parent
        self.child_type, self.child_id = child
        self.relation = relation


def _formal_chain(
    focus: tuple[str, str],
    edges: list[LineageEdge],
    titles: dict,
    hrefs: dict,
) -> tuple[set[tuple[str, str]], list[_ViewEdge]]:
    """Project stored edges onto Dataset → Schema → Pipeline → Features → Experiment → Model → Validation."""
    hidden = set(_CHAIN_HIDDEN)
    if focus[0] in hidden:
        hidden.discard(focus[0])

    visible: list[tuple[tuple[str, str], tuple[str, str], str]] = []
    artifact_sources: dict[tuple[str, str], list[tuple[str, str]]] = {}
    artifact_targets: dict[tuple[str, str], list[tuple[tuple[str, str], str]]] = {}
    for edge in edges:
        parent = (edge.parent_type, edge.parent_id)
        child = (edge.child_type, edge.child_id)
        relation = edge.relation or "derived_from"
        if parent[0] in hidden or child[0] in hidden:
            if child[0] == "feature_artifact" and parent[0] not in hidden:
                artifact_sources.setdefault(child, []).append(parent)
            if parent[0] == "feature_artifact" and child[0] not in hidden:
                artifact_targets.setdefault(parent, []).append((child, relation))
            continue
        visible.append((parent, child, relation))

    for artifact, children in artifact_targets.items():
        origins = [node for node in artifact_sources.get(artifact, []) if node[0] == "feature_set"]
        if not origins:
            origins = artifact_sources.get(artifact, [])
        for origin in origins:
            for child, relation in children:
                if origin != child:
                    visible.append((origin, child, relation))

    children_of: dict[tuple[str, str], list[tuple[str, str]]] = {}
    parents_of: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for parent, child, _relation in visible:
        children_of.setdefault(parent, []).append(child)
        parents_of.setdefault(child, []).append(parent)

    def downstream(start: tuple[str, str]) -> set[tuple[str, str]]:
        seen: set[tuple[str, str]] = set()
        stack = [start]
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            stack.extend(children_of.get(node, []))
        return seen

    present = {focus}
    for parent, child, _relation in visible:
        present.add(parent)
        present.add(child)

    drop: set[tuple[tuple[str, str], tuple[str, str]]] = set()
    extra: list[tuple[tuple[str, str], tuple[str, str], str]] = []
    for dataset in [node for node in present if node[0] in {"dataset", "dataset_version"}]:
        reached = downstream(dataset)
        feature_sets = [node for node in reached if node[0] == "feature_set"]
        pipelines = {node for node in reached if node[0] == "pipeline_version"}
        for feature in feature_sets:
            for parent in parents_of.get(feature, []):
                if parent[0] == "pipeline_version":
                    pipelines.add(parent)
        schemas = [node for node in children_of.get(dataset, []) if node[0] == "schema_mapping"]
        schemas.extend(node for node in reached if node[0] == "schema_mapping" and node not in schemas)
        schema = schemas[0] if schemas else ("schema_mapping", f"ds{dataset[1]}")
        if not pipelines and not feature_sets and schema not in present and schema not in schemas:
            continue
        for child in children_of.get(dataset, []):
            if child != schema:
                drop.add((dataset, child))
        if pipelines:
            for child in children_of.get(schema, []):
                if child[0] == "feature_set":
                    drop.add((schema, child))
        extra.append((dataset, schema, "mapped_by"))
        for target in pipelines or feature_sets:
            relation = "preprocessed_by" if target[0] == "pipeline_version" else "derived_from"
            extra.append((schema, target, relation))
        _label_dataset(dataset, titles, hrefs)
        _label_schema(schema, dataset[1], titles, hrefs)

    chosen: list[_ViewEdge] = []
    seen_pairs: set[tuple[tuple[str, str], tuple[str, str]]] = set()
    for parent, child, relation in [*visible, *extra]:
        pair = (parent, child)
        if pair in drop or parent == child or pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        chosen.append(_ViewEdge(parent, child, relation))

    nodes = {focus}
    for edge in chosen:
        nodes.add((edge.parent_type, edge.parent_id))
        nodes.add((edge.child_type, edge.child_id))
    return nodes, chosen


def _dataset_row(dataset_id: str):
    try:
        return db.session.get(Dataset, int(dataset_id))
    except (TypeError, ValueError):
        return None


def _label_dataset(node: tuple[str, str], titles: dict, hrefs: dict) -> None:
    row = _dataset_row(node[1])
    if row is None:
        return
    titles[node] = f"{row.name} {row.version}".strip()
    hrefs[node] = f"/datasets/{row.id}"


def _label_schema(node: tuple[str, str], dataset_id: str, titles: dict, hrefs: dict) -> None:
    row = _dataset_row(dataset_id)
    version = row.version if row is not None else ""
    titles[node] = version or titles.get(node) or "Schema mapping"
    hrefs[node] = f"/datasets/{row.id if row is not None else dataset_id}"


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
