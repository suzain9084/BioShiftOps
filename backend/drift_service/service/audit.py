"""Audit events and the chain from a model to a validation decision."""

from __future__ import annotations

from drift_service.db_utils.database import db
from drift_service.model.drift import AuditEvent, LineageEdge, utcnow
from drift_service.service.report import report_audit, report_lineage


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


def link(
    owner: str,
    parent_type: str,
    parent_id,
    child_type: str,
    child_id,
    relation: str = "derived_from",
    parent_title: str = "",
    child_title: str = "",
    parent_href: str = "",
    child_href: str = "",
) -> None:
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
    report_lineage(
        owner,
        parent_type,
        parent,
        child_type,
        child,
        relation,
        parent_title=parent_title,
        child_title=child_title,
        parent_href=parent_href,
        child_href=child_href,
    )
