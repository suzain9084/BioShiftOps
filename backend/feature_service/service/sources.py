"""Read normalized subjects from the dataset catalog."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from feature_service.db_utils.database import data_dir, dataset_database_url
from feature_service.service.constants import ALIASES, CANONICAL_SIGNALS
from feature_service.service.errors import FeatureError


def require_dataset(owner: str, dataset_id: int) -> dict:
    dataset, _subjects = load_dataset(owner, dataset_id)
    return dataset


def load_dataset(owner: str, dataset_id: int) -> tuple[dict, list[dict]]:
    """Return one owned dataset and its normalized subjects."""
    url = dataset_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        raise FeatureError("Dataset catalog is not available.", 503)
    try:
        engine = create_engine(url, future=True)
        with engine.connect() as connection:
            dataset = _dataset_row(connection, dataset_id)
            if dataset is None:
                aliases = {}
                subjects = []
            else:
                aliases = _manifest_aliases(connection, dataset.get("active_manifest_id"))
                subjects = _subjects(connection, dataset_id, aliases)
    except FeatureError:
        raise
    except SQLAlchemyError as exc:
        raise FeatureError("Dataset catalog is not available.", 503) from exc
    finally:
        if "engine" in locals():
            engine.dispose()
    if dataset is None or str(dataset.get("owner_user_id") or "") != str(owner):
        raise FeatureError("Dataset not found.", 404)
    return dataset, subjects


def _dataset_row(connection, dataset_id: int) -> dict | None:
    row = connection.execute(
        text(
            """
            SELECT id, name, version, owner_user_id, active_manifest_id
            FROM datasets
            WHERE id = :id
            """
        ),
        {"id": int(dataset_id)},
    ).mappings().first()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "name": row["name"] or "",
        "version": row["version"] or "",
        "owner_user_id": str(row["owner_user_id"] or ""),
        "active_manifest_id": row["active_manifest_id"],
    }


def _subjects(connection, dataset_id: int, aliases: dict[str, str]) -> list[dict]:
    rows = connection.execute(
        text(
            """
            SELECT id, original_subject_id, canonical_subject_id, status
            FROM dataset_subjects
            WHERE dataset_id = :dataset_id
            ORDER BY canonical_subject_id ASC, id ASC
            """
        ),
        {"dataset_id": int(dataset_id)},
    ).mappings().all()
    signals = connection.execute(
        text(
            """
            SELECT subject_id, signal_name, file_name, file_path
            FROM normalized_signals
            WHERE dataset_id = :dataset_id
            ORDER BY id ASC
            """
        ),
        {"dataset_id": int(dataset_id)},
    ).mappings().all()
    by_subject: dict[int, list] = {}
    for signal in signals:
        by_subject.setdefault(int(signal["subject_id"]), []).append(signal)
    subjects = []
    for row in rows:
        if str(row["status"] or "") == "removed":
            continue
        mapped, meta = _signal_map(by_subject.get(int(row["id"]), []), aliases)
        if not mapped:
            continue
        original = str(row["original_subject_id"] or "")
        code = str(row["canonical_subject_id"] or original or row["id"])
        subjects.append(
            {
                "id": int(row["id"]),
                "subject_code": code,
                "original": original,
                "participant": str(meta.get("participant") or original or code),
                "label": meta.get("label"),
                "condition": str(meta.get("condition") or ""),
                "cohort": str(meta.get("cohort") or meta.get("condition") or ""),
                "signals": mapped,
            }
        )
    return subjects


def _signal_map(rows: list, aliases: dict[str, str]) -> tuple[dict[str, str], dict]:
    mapped: dict[str, str] = {}
    meta: dict = {}
    for row in rows:
        path = Path(str(row["file_path"] or ""))
        if not path.is_file():
            continue
        if not _inside_data(path):
            raise FeatureError("Signal file is outside the data directory.")
        if not meta:
            meta = _read_meta(path.parent / "meta.json")
        canonical = canonical_name(str(row["signal_name"] or ""), str(row["file_name"] or ""), aliases)
        if canonical and canonical not in mapped:
            mapped[canonical] = str(path)
    return mapped, meta


def canonical_name(signal_name: str, file_name: str, aliases: dict[str, str]) -> str | None:
    candidates = [signal_name, Path(file_name).stem]
    for candidate in candidates:
        key = candidate.strip()
        lowered = key.lower()
        if not lowered:
            continue
        if lowered in aliases:
            return aliases[lowered]
        if lowered in CANONICAL_SIGNALS or lowered.startswith(("physio.", "neuro.", "behavior.")):
            return lowered
        if lowered in ALIASES:
            return ALIASES[lowered]
        for alias, canonical in sorted(ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
            if lowered.startswith(alias + "_") or lowered.startswith(alias + "-"):
                return canonical
    return None


def _manifest_aliases(connection, snapshot_id) -> dict[str, str]:
    if snapshot_id in (None, ""):
        return {}
    try:
        row = connection.execute(
            text("SELECT document_json FROM manifest_snapshots WHERE id = :id"),
            {"id": int(snapshot_id)},
        ).mappings().first()
    except SQLAlchemyError:
        return {}
    if row is None:
        return {}
    document = _json_object(row["document_json"])
    metadata = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    found = _schema_aliases(metadata)
    for subject in document.get("subjects") or []:
        if not isinstance(subject, dict):
            continue
        for signal in subject.get("signals") or []:
            if not isinstance(signal, dict):
                continue
            name = str(signal.get("name") or "").strip().lower()
            canonical = str(signal.get("canonical_name") or "").strip()
            if name and canonical:
                found.setdefault(name, canonical)
    return found


def _schema_aliases(metadata: dict) -> dict[str, str]:
    mapping = metadata.get("schema_mapping") if isinstance(metadata, dict) else None
    if not isinstance(mapping, dict):
        return {}
    source = mapping.get("signals") if isinstance(mapping.get("signals"), dict) else mapping
    found = {}
    reserved = {"files", "labels", "subject", "annotations", "signals"}
    for key, value in source.items():
        if key in reserved or not isinstance(key, str) or not isinstance(value, str):
            continue
        name = key.strip()
        canonical = value.strip()
        if not name or " " in name or not canonical or " " in canonical:
            continue
        found[name.lower()] = canonical
    return found


def _read_meta(path: Path) -> dict:
    if not path.is_file() or not _inside_data(path):
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _json_object(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _inside_data(path: Path) -> bool:
    root = data_dir().resolve()
    resolved = path.resolve()
    return resolved == root or root in resolved.parents


def _sqlite_file(url: str) -> Path | None:
    if not url.startswith("sqlite:"):
        return None
    raw = url.split("sqlite:///", 1)[-1]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)
