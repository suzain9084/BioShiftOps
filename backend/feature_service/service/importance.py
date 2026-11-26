"""Feature importance from a completed platform model, when one exists."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from feature_service.db_utils.database import data_dir, platform_database_url


def feature_importance(feature_names: list[str], feature_set: str) -> dict:
    """Return ranked importances when a trained model shares these features."""
    empty = {"available": False, "model": "", "scores": []}
    if not feature_names:
        return empty
    url = platform_database_url()
    path = _sqlite_file(url)
    if path is not None and not path.is_file():
        return empty
    try:
        engine = create_engine(url, future=True)
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT id, name, model_type, feature_set_version, artifact_path, summary_json
                    FROM experiments
                    WHERE status = 'COMPLETED' AND artifact_path IS NOT NULL AND artifact_path != ''
                    ORDER BY id DESC
                    LIMIT 25
                    """
                )
            ).mappings().all()
    except SQLAlchemyError:
        return empty
    finally:
        if "engine" in locals():
            engine.dispose()
    wanted = set(feature_names)
    for row in rows:
        if not _related(row, wanted, feature_set):
            continue
        loaded = _scores_from_artifact(str(row["artifact_path"] or ""), wanted)
        if loaded is None:
            continue
        names, scores = loaded
        order = np.argsort(scores)[::-1]
        ranked = []
        for rank, index in enumerate(order, start=1):
            ranked.append({"feature": names[int(index)], "importance": float(scores[int(index)]), "rank": rank})
        label = f"{row['model_type']} · {row['name'] or 'experiment'} #{row['id']}"
        return {"available": True, "model": label, "experiment_id": int(row["id"]), "scores": ranked[:20]}
    return empty


def _related(row, wanted: set[str], feature_set: str) -> bool:
    if feature_set and str(row["feature_set_version"] or "") == feature_set:
        return True
    summary = _json_object(row["summary_json"])
    columns = summary.get("feature_columns") or []
    return bool(wanted.intersection(str(name) for name in columns))


def _scores_from_artifact(artifact_path: str, wanted: set[str]):
    path = _existing(artifact_path)
    if path is None:
        return None
    try:
        import joblib

        blob = joblib.load(path)
    except Exception:
        return None
    if not isinstance(blob, dict):
        return None
    names = [str(name) for name in (blob.get("feature_names") or [])]
    estimator = blob.get("estimator")
    scores = _importance_vector(estimator)
    if scores is None or len(scores) != len(names):
        return None
    kept = [(name, float(score)) for name, score in zip(names, scores) if name in wanted and np.isfinite(score)]
    if not kept:
        return None
    return [name for name, _score in kept], np.asarray([score for _name, score in kept], dtype=float)


def _importance_vector(estimator):
    model = estimator
    if hasattr(estimator, "named_steps"):
        steps = list(estimator.named_steps.values())
        model = steps[-1] if steps else estimator
    if hasattr(model, "feature_importances_"):
        return np.asarray(model.feature_importances_, dtype=float).ravel()
    if hasattr(model, "coef_"):
        coef = np.abs(np.asarray(model.coef_, dtype=float))
        if coef.ndim == 2:
            coef = coef.mean(axis=0)
        return coef.ravel()
    return None


def _existing(artifact_path: str) -> Path | None:
    path = Path(artifact_path)
    if path.is_file():
        return path
    alternate = data_dir() / artifact_path
    if alternate.is_file():
        return alternate
    return None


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


def _sqlite_file(url: str) -> Path | None:
    if not url.startswith("sqlite:"):
        return None
    raw = url.split("sqlite:///", 1)[-1]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)
