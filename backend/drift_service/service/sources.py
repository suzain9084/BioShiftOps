"""Read feature tables, registered models, and dataset quality from their own databases."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from drift_service.db_utils.database import (
    data_dir,
    dataset_database_url,
    experiment_database_url,
    feature_database_url,
)
from drift_service.service.constants import METADATA_COLUMNS
from drift_service.service.errors import DriftError


def load_feature_table(owner: str, dataset_id: int, pipeline_version_id: int) -> dict:
    """Load one owned pipeline and the feature files cached for a dataset."""
    url = feature_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        raise DriftError("Feature store is not available.", 503)
    try:
        engine = create_engine(url, future=True)
        with engine.connect() as connection:
            pipeline = _pipeline_row(connection, pipeline_version_id)
            artifacts = _artifact_rows(connection, dataset_id, pipeline_version_id)
    except DriftError:
        raise
    except SQLAlchemyError as exc:
        raise DriftError("Feature store is not available.", 503) from exc
    finally:
        if "engine" in locals():
            engine.dispose()

    if pipeline is None or str(pipeline["owner_user_id"]) != str(owner):
        raise DriftError("Pipeline not found.", 404)
    owned = [row for row in artifacts if str(row["owner_user_id"]) == str(owner)]
    if not owned:
        raise DriftError("Extract features before measuring drift.")

    frames = []
    for artifact in owned:
        file_path = _data_file(artifact["storage_path"], "A cached feature file is missing. Extract features again.")
        try:
            frames.append(pd.read_csv(file_path))
        except (OSError, pd.errors.ParserError, UnicodeError) as exc:
            raise DriftError(f"Feature file for subject {artifact['subject_code']} could not be read.") from exc
    frame = pd.concat(frames, ignore_index=True)
    sort_columns = [column for column in ("participant", "subject_code", "window_start") if column in frame.columns]
    if sort_columns:
        frame = frame.sort_values(sort_columns).reset_index(drop=True)
    config = pipeline["config"]
    return {
        "pipeline_id": int(pipeline["id"]),
        "pipeline_hash": pipeline["pipeline_hash"],
        "config": config,
        "dataset_id": int(dataset_id),
        "signals": [str(name) for name in (config.get("signals") or [])],
        "normalization": str((config.get("normalization") or {}).get("method") or "zscore"),
        "feature_columns": _feature_columns(frame, owned),
        "frame": frame,
    }


def load_model(owner: str, model_version_id: int) -> dict:
    url = experiment_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        raise DriftError("Model registry is not available.", 503)
    try:
        engine = create_engine(url, future=True)
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT mv.id, mv.dataset_id, mv.dataset_version, mv.pipeline_version_id,
                           mv.artifact_path, mv.metrics_json, mv.status, mv.version,
                           rm.name AS model_name, rm.owner_user_id,
                           e.model_type, e.hyperparameters_json, e.seed
                    FROM model_versions mv
                    JOIN registered_models rm ON rm.id = mv.model_id
                    JOIN experiments e ON e.id = mv.experiment_id
                    WHERE mv.id = :id
                    """
                ),
                {"id": int(model_version_id)},
            ).mappings().first()
    except SQLAlchemyError as exc:
        raise DriftError("Model registry is not available.", 503) from exc
    finally:
        if "engine" in locals():
            engine.dispose()
    if row is None or str(row["owner_user_id"] or "") != str(owner):
        raise DriftError("Model version not found.", 404)
    artifact = str(row["artifact_path"] or "")
    if not artifact:
        raise DriftError("Registered model has no artifact.")
    return {
        "id": int(row["id"]),
        "name": str(row["model_name"] or ""),
        "version": str(row["version"] or ""),
        "dataset_id": int(row["dataset_id"]),
        "dataset_version": str(row["dataset_version"] or ""),
        "pipeline_version_id": int(row["pipeline_version_id"]),
        "artifact_path": str(_data_file(artifact, "The trained model file is missing.")),
        "metrics": _json_object(row["metrics_json"]),
        "status": str(row["status"] or ""),
        "model_type": str(row["model_type"] or "logistic_regression"),
        "hyperparameters": _json_object(row["hyperparameters_json"]),
        "seed": int(row["seed"] or 0),
    }


def update_model_status(owner: str, model_version_id: int, status: str) -> None:
    """Write the revalidation decision back onto a model that is not archived."""
    url = experiment_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        return
    try:
        engine = create_engine(url, future=True)
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE model_versions
                    SET status = :status
                    WHERE id = :id
                      AND status != 'ARCHIVED'
                      AND model_id IN (
                          SELECT id FROM registered_models WHERE owner_user_id = :owner
                      )
                    """
                ),
                {"status": status, "id": int(model_version_id), "owner": str(owner)},
            )
    except SQLAlchemyError:
        return
    finally:
        if "engine" in locals():
            engine.dispose()


def latest_quality(owner: str, dataset_id: int) -> dict | None:
    url = dataset_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        return None
    try:
        engine = create_engine(url, future=True)
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT id, status, components_json
                    FROM quality_reports
                    WHERE dataset_id = :dataset_id AND owner_user_id = :owner
                    ORDER BY id DESC
                    LIMIT 1
                    """
                ),
                {"dataset_id": int(dataset_id), "owner": str(owner)},
            ).mappings().first()
    except SQLAlchemyError:
        return None
    finally:
        if "engine" in locals():
            engine.dispose()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "status": str(row["status"] or "UNKNOWN"),
        "components": _json_object(row["components_json"]),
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
            SELECT id, owner_user_id, subject_code, storage_path, columns_json
            FROM feature_artifacts
            WHERE dataset_id = :dataset_id AND pipeline_version_id = :pipeline_version_id
            ORDER BY subject_code ASC, id ASC
            """
        ),
        {"dataset_id": int(dataset_id), "pipeline_version_id": int(pipeline_version_id)},
    ).mappings().all()
    return [
        {
            "owner_user_id": str(row["owner_user_id"] or ""),
            "subject_code": row["subject_code"] or "",
            "storage_path": row["storage_path"] or "",
            "columns": _json_list(row["columns_json"]),
        }
        for row in rows
    ]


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


def _data_file(storage_path: str, missing_message: str) -> Path:
    if not storage_path:
        raise DriftError(missing_message)
    path = Path(storage_path)
    if not path.is_file():
        raise DriftError(missing_message)
    root = data_dir().resolve()
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        raise DriftError("A stored file is outside the data directory.")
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
