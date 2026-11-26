"""Read cached feature tables produced by the feature service."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from experiment_service.db_utils.database import data_dir, feature_database_url
from experiment_service.service.constants import METADATA_COLUMNS
from experiment_service.service.errors import ExperimentError
from experiment_service.service.hashing import stable_hash


def load_snapshot(owner: str, dataset_id: int, pipeline_version_id: int) -> dict:
    """Load one owned pipeline and the feature files it cached for a dataset."""
    url = feature_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        raise ExperimentError("Feature store is not available.", 503)
    try:
        engine = create_engine(url, future=True)
        with engine.connect() as connection:
            pipeline = _pipeline_row(connection, pipeline_version_id)
            artifacts = _artifact_rows(connection, dataset_id, pipeline_version_id)
    except ExperimentError:
        raise
    except SQLAlchemyError as exc:
        raise ExperimentError("Feature store is not available.", 503) from exc
    finally:
        if "engine" in locals():
            engine.dispose()

    if pipeline is None or str(pipeline["owner_user_id"]) != str(owner):
        raise ExperimentError("Pipeline not found.", 404)
    owned = [row for row in artifacts if str(row["owner_user_id"]) == str(owner)]
    if not owned:
        raise ExperimentError("Extract features before training.", 400)

    frames = []
    for artifact in owned:
        file_path = _feature_file(artifact["storage_path"])
        try:
            frames.append(pd.read_csv(file_path))
        except (OSError, pd.errors.ParserError, UnicodeError) as exc:
            raise ExperimentError(f"Feature file for subject {artifact['subject_code']} could not be read.") from exc
    frame = pd.concat(frames, ignore_index=True)
    sort_columns = [column for column in ("participant", "subject_code", "window_start") if column in frame.columns]
    if sort_columns:
        frame = frame.sort_values(sort_columns).reset_index(drop=True)

    checksums = sorted(row["checksum"] for row in owned)
    artifact_ids = sorted(int(row["id"]) for row in owned)
    versions = {str(row["dataset_version"] or "") for row in owned}
    feature_sets = {str(row["feature_set_version"] or "") for row in owned}
    config = pipeline["config"]
    return {
        "pipeline_id": int(pipeline["id"]),
        "pipeline_name": pipeline["name"],
        "pipeline_version": pipeline["version"],
        "pipeline_hash": pipeline["pipeline_hash"],
        "config": config,
        "dataset_id": int(dataset_id),
        "dataset_version": next(iter(versions)) if len(versions) == 1 else "",
        "feature_set_version": next(iter(feature_sets)) if len(feature_sets) == 1 else (config.get("feature_set") or ""),
        "feature_checksum": stable_hash({"artifact_ids": artifact_ids, "checksums": checksums}),
        "feature_artifact_ids": artifact_ids,
        "normalization": str((config.get("normalization") or {}).get("method") or "zscore"),
        "feature_columns": _feature_columns(frame, owned),
        "frame": frame,
    }


def _pipeline_row(connection, pipeline_version_id: int) -> dict | None:
    row = connection.execute(
        text(
            """
            SELECT id, owner_user_id, name, version, config_json, pipeline_hash
            FROM pipeline_versions
            WHERE id = :id
            """
        ),
        {"id": int(pipeline_version_id)},
    ).mappings().first()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "owner_user_id": str(row["owner_user_id"] or ""),
        "name": row["name"] or "",
        "version": row["version"] or "",
        "pipeline_hash": row["pipeline_hash"] or "",
        "config": _json_object(row["config_json"]),
    }


def _artifact_rows(connection, dataset_id: int, pipeline_version_id: int) -> list[dict]:
    rows = connection.execute(
        text(
            """
            SELECT id, owner_user_id, dataset_id, dataset_version, subject_id, subject_code,
                   pipeline_version_id, feature_set_version, storage_path, checksum, columns_json
            FROM feature_artifacts
            WHERE dataset_id = :dataset_id AND pipeline_version_id = :pipeline_version_id
            ORDER BY subject_code ASC, id ASC
            """
        ),
        {"dataset_id": int(dataset_id), "pipeline_version_id": int(pipeline_version_id)},
    ).mappings().all()
    found = []
    for row in rows:
        found.append(
            {
                "id": int(row["id"]),
                "owner_user_id": str(row["owner_user_id"] or ""),
                "dataset_version": row["dataset_version"] or "",
                "subject_code": row["subject_code"] or "",
                "feature_set_version": row["feature_set_version"] or "",
                "storage_path": row["storage_path"] or "",
                "checksum": row["checksum"] or "",
                "columns": _json_list(row["columns_json"]),
            }
        )
    return found


def _feature_columns(frame: pd.DataFrame, artifacts: list[dict]) -> list[str]:
    ordered: list[str] = []
    seen = set()
    for artifact in artifacts:
        for name in artifact["columns"]:
            if name in METADATA_COLUMNS or name in seen or name not in frame.columns:
                continue
            seen.add(name)
            ordered.append(name)
    if ordered:
        return ordered
    return [name for name in frame.columns if name not in METADATA_COLUMNS]


def _feature_file(storage_path: str) -> Path:
    if not storage_path:
        raise ExperimentError("A feature artifact has no stored file.")
    path = Path(storage_path)
    if not path.is_file():
        raise ExperimentError("A cached feature file is missing. Extract features again.")
    root = data_dir().resolve()
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        raise ExperimentError("A feature file is outside the data directory.")
    return resolved


def _json_object(value) -> dict:
    parsed = _parse_json(value)
    return parsed if isinstance(parsed, dict) else {}


def _json_list(value) -> list:
    parsed = _parse_json(value)
    return parsed if isinstance(parsed, list) else []


def _parse_json(value):
    if value is None or isinstance(value, (dict, list)):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return None


def _sqlite_file(url: str) -> Path | None:
    if not url.startswith("sqlite:"):
        return None
    raw = url.split("sqlite:///", 1)[-1]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)
