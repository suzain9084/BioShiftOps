"""Forward audit events and lineage edges to the dataset service."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def report_audit(owner: str, action: str, entity_type: str, entity_id, metadata: dict | None = None) -> None:
    _post(
        "/api/datasets/audit",
        owner,
        {
            "action": action,
            "entity_type": entity_type,
            "entity_id": str(entity_id),
            "metadata": metadata or {},
        },
    )


def report_lineage(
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
    _post(
        "/api/datasets/lineage",
        owner,
        {
            "parent_type": parent_type,
            "parent_id": str(parent_id),
            "child_type": child_type,
            "child_id": str(child_id),
            "relation": relation,
            "parent_title": parent_title,
            "child_title": child_title,
            "parent_href": parent_href,
            "child_href": child_href,
        },
    )


def _post(path: str, owner: str, payload: dict) -> None:
    base = (os.getenv("DATASET_SERVICE_URL") or "").strip().rstrip("/")
    if not base or not str(owner or "").strip():
        return
    try:
        import httpx

        response = httpx.post(
            f"{base}{path}",
            json=payload,
            headers={"X-User-Id": str(owner)},
            timeout=3,
        )
        if response.status_code >= 400:
            logger.warning("Dataset service rejected %s (%s)", path, response.status_code)
    except Exception:
        logger.warning("Could not report %s to the dataset service", path, exc_info=True)
