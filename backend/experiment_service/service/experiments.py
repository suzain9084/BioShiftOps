"""Create experiments, train them, and register the resulting models."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import joblib

from experiment_service.db_utils.database import data_dir, db
from experiment_service.model.experiment import (
    Experiment,
    ExperimentLog,
    ExperimentMetric,
    Job,
    ModelVersion,
    RegisteredModel,
    utcnow,
)
from experiment_service.service.constants import (
    CODE_VERSION,
    COMPARE_METRICS,
    GROUP_COLUMNS,
    MODEL_STATUSES,
    MODEL_TYPES,
    SPLIT_STRATEGIES,
)
from experiment_service.service.errors import ExperimentError
from experiment_service.service.features import load_snapshot
from experiment_service.service.hashing import stable_hash
from experiment_service.service.lineage import audit, connected_graph, link_features, link_model
from experiment_service.service.training import cross_validate, require_model_runtime, validate_training_frame
from experiment_service.service.worker import worker_enabled


METRIC_KEYS = (
    "precision_macro",
    "recall_macro",
    "f1_macro",
    "balanced_accuracy",
    "roc_auc",
    "average_precision",
    "brier",
    "fit_seconds",
    "n_rows",
    "n_participants",
    "n_splits_completed",
    "n_splits_requested",
)
FOLD_METRIC_KEYS = (
    "precision_macro",
    "recall_macro",
    "f1_macro",
    "balanced_accuracy",
    "roc_auc",
    "average_precision",
    "brier",
)


def list_experiments(owner: str) -> list[Experiment]:
    return (
        db.session.query(Experiment)
        .filter_by(owner_user_id=owner)
        .order_by(Experiment.id.desc())
        .all()
    )


def get_experiment(owner: str, experiment_id: int) -> Experiment:
    row = db.session.get(Experiment, int(experiment_id))
    if row is None or row.owner_user_id != owner:
        raise ExperimentError("Experiment not found.", 404)
    return row


def list_metrics(owner: str, experiment_id: int) -> list[ExperimentMetric]:
    experiment = get_experiment(owner, experiment_id)
    return (
        db.session.query(ExperimentMetric)
        .filter_by(experiment_id=experiment.id)
        .order_by(ExperimentMetric.split_index.asc(), ExperimentMetric.id.asc())
        .all()
    )


def list_logs(owner: str, experiment_id: int) -> list[ExperimentLog]:
    experiment = get_experiment(owner, experiment_id)
    return (
        db.session.query(ExperimentLog)
        .filter_by(experiment_id=experiment.id)
        .order_by(ExperimentLog.id.asc())
        .all()
    )


def list_jobs(owner: str) -> list[Job]:
    return db.session.query(Job).filter_by(owner_user_id=owner).order_by(Job.id.desc()).all()


def get_job(owner: str, job_id: int) -> Job:
    row = db.session.get(Job, int(job_id))
    if row is None or row.owner_user_id != owner:
        raise ExperimentError("Job not found.", 404)
    return row


def create_experiment(owner: str, payload: dict, sync: bool | None = None) -> Experiment:
    dataset_id = _required_int(payload, "dataset_id", aliases=("dataset_version_id",))
    pipeline_id = _required_int(payload, "pipeline_version_id")
    model_type = str(payload.get("model_type") or "random_forest").strip()
    strategy = str(payload.get("split_strategy") or "group_kfold").strip()
    if model_type not in MODEL_TYPES:
        raise ExperimentError(f"Model type must be one of: {', '.join(MODEL_TYPES)}.")
    if strategy not in SPLIT_STRATEGIES:
        raise ExperimentError(f"Split strategy must be one of: {', '.join(SPLIT_STRATEGIES)}.")
    require_model_runtime(model_type)
    hyperparameters = payload.get("hyperparameters") or {}
    if not isinstance(hyperparameters, dict):
        raise ExperimentError("hyperparameters must be an object.")
    group_by = str(payload.get("group_by") or "participant").strip()
    if group_by not in GROUP_COLUMNS:
        raise ExperimentError(f"group_by must be one of: {', '.join(GROUP_COLUMNS)}.")
    n_splits = _bounded_int(payload.get("n_splits"), 4, 2, 50, "n_splits")
    seed = _bounded_int(payload.get("seed"), 42, 0, 2_147_483_647, "seed")
    snapshot = load_snapshot(owner, dataset_id, pipeline_id)
    validate_training_frame(snapshot["frame"], group_by)
    if not snapshot["feature_columns"]:
        raise ExperimentError("Feature table has no feature columns.")
    name = str(payload.get("name") or "").strip() or f"{model_type}-dataset-{dataset_id}"
    source_id = payload.get("source_experiment_id")
    experiment = Experiment(
        owner_user_id=owner,
        name=name[:200],
        dataset_id=dataset_id,
        dataset_version=snapshot["dataset_version"],
        pipeline_version_id=pipeline_id,
        pipeline_hash=snapshot["pipeline_hash"],
        feature_set_version=snapshot["feature_set_version"],
        feature_checksum=snapshot["feature_checksum"],
        feature_artifact_ids=list(snapshot["feature_artifact_ids"]),
        model_type=model_type,
        hyperparameters_json=hyperparameters,
        split_strategy=strategy,
        n_splits=n_splits,
        group_by=group_by,
        seed=seed,
        status="QUEUED",
        source_experiment_id=int(source_id) if source_id not in (None, "") else None,
    )
    experiment.config_hash = _config_hash(experiment, snapshot["normalization"])
    db.session.add(experiment)
    db.session.flush()
    inline = (not worker_enabled()) if sync is None else bool(sync)
    job = Job(
        owner_user_id=owner,
        job_type="experiment",
        status="RUNNING" if inline else "QUEUED",
        experiment_id=experiment.id,
        payload_json={"sync": inline},
        started_at=utcnow() if inline else None,
    )
    db.session.add(job)
    _log(experiment.id, "Experiment queued.")
    audit(owner, "EXPERIMENT_STARTED", "experiment", experiment.id, {"model_type": model_type, "split_strategy": strategy})
    db.session.commit()
    experiment_id = experiment.id
    job_id = job.id
    if not inline:
        return db.session.get(Experiment, experiment_id)
    finished = run_experiment(experiment_id)
    job = db.session.get(Job, job_id)
    job.status = "COMPLETED" if finished.status == "COMPLETED" else "FAILED"
    job.error_message = finished.error_message or ""
    job.result_json = {"experiment_status": finished.status}
    job.finished_at = utcnow()
    db.session.commit()
    return db.session.get(Experiment, experiment_id)


def run_experiment(experiment_id: int) -> Experiment:
    experiment = db.session.get(Experiment, int(experiment_id))
    if experiment is None:
        raise ExperimentError("Experiment not found.", 404)
    if experiment.status == "COMPLETED" and experiment.artifact_path:
        return experiment
    owner = experiment.owner_user_id
    experiment.status = "RUNNING"
    experiment.started_at = experiment.started_at or utcnow()
    experiment.error_message = ""
    _log(experiment.id, f"Training {experiment.model_type} with {experiment.split_strategy}.")
    db.session.commit()
    try:
        snapshot = load_snapshot(owner, experiment.dataset_id, experiment.pipeline_version_id)
        if snapshot["feature_checksum"] != experiment.feature_checksum or snapshot["pipeline_hash"] != experiment.pipeline_hash:
            raise ExperimentError("Features or the pipeline changed after the experiment was queued. Create a new experiment.")
        _log(
            experiment.id,
            f"Feature table ready: {len(snapshot['frame'])} windows from {len(snapshot['feature_artifact_ids'])} feature files.",
        )
        db.session.commit()
        trained = cross_validate(
            snapshot["frame"],
            snapshot["feature_columns"],
            {
                "model_type": experiment.model_type,
                "hyperparameters": experiment.hyperparameters_json or {},
                "seed": experiment.seed,
                "normalization": snapshot["normalization"],
                "split_strategy": experiment.split_strategy,
                "n_splits": experiment.n_splits,
                "group_by": experiment.group_by,
            },
        )
        for fold in trained["folds"]:
            _log(
                experiment.id,
                "Fold {index}: F1 {f1}, precision {precision}, recall {recall}".format(
                    index=int(fold.get("split_index", 0)) + 1,
                    f1=_plain_metric(fold.get("f1_macro")),
                    precision=_plain_metric(fold.get("precision_macro")),
                    recall=_plain_metric(fold.get("recall_macro")),
                ),
            )
        folder = data_dir() / "artifacts" / "experiments" / str(experiment.id)
        folder.mkdir(parents=True, exist_ok=True)
        model_path = folder / "model.joblib"
        joblib.dump(
            {
                "estimator": trained["estimator"],
                "feature_names": trained["feature_names"],
                "labels": trained["labels"],
                "config_hash": experiment.config_hash,
                "code_version": CODE_VERSION,
            },
            model_path,
        )
        snapshot["frame"].head(5000).to_csv(folder / "features_preview.csv", index=False)
        (folder / "config.json").write_text(
            json.dumps(_stored_config(experiment, snapshot["normalization"]), indent=2, sort_keys=True),
            encoding="utf-8",
        )
        experiment = db.session.get(Experiment, experiment_id)
        db.session.query(ExperimentMetric).filter_by(experiment_id=experiment.id).delete()
        _store_metrics(experiment.id, trained)
        summary = _summary(trained, experiment, snapshot, model_path)
        experiment.artifact_path = str(model_path)
        experiment.summary_json = summary
        experiment.status = "COMPLETED"
        experiment.finished_at = utcnow()
        experiment.error_message = ""
        link_features(experiment)
        _log(experiment.id, f"Completed. Macro-F1 {trained['metrics'].get('f1_macro')}.")
        audit(owner, "EXPERIMENT_COMPLETED", "experiment", experiment.id, {"f1_macro": trained["metrics"].get("f1_macro")})
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        experiment = db.session.get(Experiment, experiment_id)
        message = getattr(exc, "message", None) or str(exc)
        if experiment is not None:
            experiment.status = "FAILED"
            experiment.error_message = message
            experiment.finished_at = utcnow()
            _log(experiment.id, message, level="ERROR")
            audit(owner, "EXPERIMENT_FAILED", "experiment", experiment.id, {"error": message})
            db.session.commit()
        else:
            raise
    return db.session.get(Experiment, experiment_id)


def reproduce_experiment(owner: str, experiment_id: int) -> dict:
    original = get_experiment(owner, experiment_id)
    clone = create_experiment(
        owner,
        {
            "name": f"Reproduce {original.name}",
            "dataset_id": original.dataset_id,
            "pipeline_version_id": original.pipeline_version_id,
            "model_type": original.model_type,
            "hyperparameters": original.hyperparameters_json or {},
            "split_strategy": original.split_strategy,
            "n_splits": original.n_splits,
            "group_by": original.group_by,
            "seed": original.seed,
            "source_experiment_id": original.id,
        },
        sync=True,
    )
    original = get_experiment(owner, experiment_id)
    left = (original.summary_json or {}).get("metrics") or {}
    right = (clone.summary_json or {}).get("metrics") or {}
    delta = None
    if left.get("f1_macro") is not None and right.get("f1_macro") is not None:
        delta = abs(float(left["f1_macro"]) - float(right["f1_macro"]))
    return {
        "original_experiment_id": original.id,
        "reproduction_experiment_id": clone.id,
        "config_match": original.config_hash == clone.config_hash,
        "original_f1": left.get("f1_macro"),
        "reproduction_f1": right.get("f1_macro"),
        "absolute_f1_delta": delta,
        "reproduction_status": clone.status,
    }


def register_model(owner: str, payload: dict) -> ModelVersion:
    if payload.get("experiment_id") in (None, ""):
        raise ExperimentError("experiment_id is required.")
    experiment = get_experiment(owner, _required_int(payload, "experiment_id"))
    if experiment.status != "COMPLETED" or not experiment.artifact_path:
        raise ExperimentError("Only a completed experiment can be registered.")
    source = Path(experiment.artifact_path)
    if not source.is_file():
        raise ExperimentError("The trained model file is missing.")
    name = str(payload.get("name") or experiment.name).strip()
    if not name:
        raise ExperimentError("Model name is required.")
    description = str(payload.get("description") or "")
    status = str(payload.get("status") or "EXPERIMENTAL").strip()
    if status not in MODEL_STATUSES:
        raise ExperimentError(f"Status must be one of: {', '.join(MODEL_STATUSES)}.")
    model = db.session.query(RegisteredModel).filter_by(owner_user_id=owner, name=name).one_or_none()
    if model is None:
        model = RegisteredModel(owner_user_id=owner, name=name[:200], description=description)
        db.session.add(model)
        db.session.flush()
    version = str(payload.get("version") or "").strip()
    if not version:
        version = f"v{len(model.versions) + 1}"
    if db.session.query(ModelVersion).filter_by(model_id=model.id, version=version).first():
        raise ExperimentError("That model version already exists.", 409)
    metrics = dict((experiment.summary_json or {}).get("metrics") or {})
    row = ModelVersion(
        model_id=model.id,
        version=version[:40],
        experiment_id=experiment.id,
        dataset_id=experiment.dataset_id,
        dataset_version=experiment.dataset_version,
        pipeline_version_id=experiment.pipeline_version_id,
        pipeline_hash=experiment.pipeline_hash,
        feature_set_version=experiment.feature_set_version,
        feature_checksum=experiment.feature_checksum,
        feature_artifact_ids=list(experiment.feature_artifact_ids or []),
        metrics_json=metrics,
        artifact_path="",
        status=status,
        size_bytes=0,
    )
    db.session.add(row)
    db.session.flush()
    destination = data_dir() / "artifacts" / "models" / f"{row.id}_{_safe_token(name)}_{_safe_token(version)}.joblib"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    row.artifact_path = str(destination)
    row.size_bytes = destination.stat().st_size
    link_model(experiment.id, row.id)
    audit(owner, "MODEL_REGISTERED", "model_version", row.id, {"name": name, "version": version, "status": status})
    if status != "EXPERIMENTAL":
        audit(owner, "MODEL_PROMOTED", "model_version", row.id, {"status": status})
    db.session.commit()
    return db.session.get(ModelVersion, row.id)


def set_model_status(owner: str, model_version_id: int, status: str) -> ModelVersion:
    status = str(status or "").strip()
    if status not in MODEL_STATUSES:
        raise ExperimentError(f"Status must be one of: {', '.join(MODEL_STATUSES)}.")
    row = _owned_model(owner, model_version_id)
    row.status = status
    action = "MODEL_ARCHIVED" if status == "ARCHIVED" else "MODEL_PROMOTED"
    audit(owner, action, "model_version", row.id, {"status": status})
    db.session.commit()
    return db.session.get(ModelVersion, row.id)


def list_models(owner: str) -> list[ModelVersion]:
    return (
        db.session.query(ModelVersion)
        .join(RegisteredModel)
        .filter(RegisteredModel.owner_user_id == owner)
        .order_by(ModelVersion.id.desc())
        .all()
    )


def get_model(owner: str, model_version_id: int) -> ModelVersion:
    return _owned_model(owner, model_version_id)


def compare_models(owner: str, model_version_ids: list[int]) -> dict:
    if not model_version_ids:
        raise ExperimentError("Select at least one model version.")
    rows = [_owned_model(owner, model_id) for model_id in model_version_ids]
    metrics = {}
    for name, direction in COMPARE_METRICS:
        values = [(row.metrics_json or {}).get(name) for row in rows]
        numeric = [(index, float(value)) for index, value in enumerate(values) if isinstance(value, (int, float))]
        best_id = None
        if numeric:
            choose = max if direction == "higher" else min
            best_index = choose(numeric, key=lambda item: item[1])[0]
            best_id = rows[best_index].id
        spread = None
        if len(numeric) >= 2:
            spread = float(max(item[1] for item in numeric) - min(item[1] for item in numeric))
        metrics[name] = {"direction": direction, "values": values, "best_model_version_id": best_id, "spread": spread}
    return {"model_ids": [row.id for row in rows], "metrics": metrics, "rows": rows}


def experiment_lineage(owner: str, experiment_id: int) -> dict:
    experiment = get_experiment(owner, experiment_id)
    return connected_graph("experiment", experiment.id)


def model_lineage(owner: str, model_version_id: int) -> dict:
    row = _owned_model(owner, model_version_id)
    return connected_graph("model_version", row.id)


def _owned_model(owner: str, model_version_id: int) -> ModelVersion:
    row = db.session.get(ModelVersion, int(model_version_id))
    if row is None or row.model is None or row.model.owner_user_id != owner:
        raise ExperimentError("Model version not found.", 404)
    return row


def _store_metrics(experiment_id: int, trained: dict) -> None:
    for name in METRIC_KEYS:
        if name not in trained["metrics"]:
            continue
        value = trained["metrics"][name]
        db.session.add(
            ExperimentMetric(
                experiment_id=experiment_id,
                metric_name=name,
                metric_value=None if value is None else float(value),
                split_index=None,
            )
        )
    for fold in trained["folds"]:
        for name in FOLD_METRIC_KEYS:
            value = fold.get(name)
            db.session.add(
                ExperimentMetric(
                    experiment_id=experiment_id,
                    metric_name=name,
                    metric_value=None if value is None else float(value),
                    split_index=int(fold["split_index"]),
                )
            )


def _summary(trained: dict, experiment: Experiment, snapshot: dict, model_path: Path) -> dict:
    folds = []
    for fold in trained["folds"]:
        item = {key: fold.get(key) for key in ("split_index", *FOLD_METRIC_KEYS)}
        item["train_groups"] = fold.get("train_groups") or []
        item["test_groups"] = fold.get("test_groups") or []
        folds.append(item)
    return {
        "metrics": trained["metrics"],
        "folds": folds,
        "confusion_matrix": trained["confusion_matrix"],
        "labels": trained["labels"],
        "resubstitution": {key: value for key, value in trained["resubstitution"].items() if key != "labels"},
        "model_size_bytes": model_path.stat().st_size,
        "config_hash": experiment.config_hash,
        "pipeline_hash": experiment.pipeline_hash,
        "feature_checksum": experiment.feature_checksum,
        "feature_artifact_ids": list(experiment.feature_artifact_ids or []),
        "feature_columns": snapshot["feature_columns"],
        "dataset_id": experiment.dataset_id,
        "dataset_version": experiment.dataset_version,
        "subject_independent": True,
    }


def _stored_config(experiment: Experiment, normalization: str) -> dict:
    return {
        "code_version": CODE_VERSION,
        "dataset_id": experiment.dataset_id,
        "dataset_version": experiment.dataset_version,
        "pipeline_version_id": experiment.pipeline_version_id,
        "pipeline_hash": experiment.pipeline_hash,
        "feature_set_version": experiment.feature_set_version,
        "feature_checksum": experiment.feature_checksum,
        "feature_artifact_ids": list(experiment.feature_artifact_ids or []),
        "model_type": experiment.model_type,
        "hyperparameters": experiment.hyperparameters_json or {},
        "split_strategy": experiment.split_strategy,
        "n_splits": experiment.n_splits,
        "group_by": experiment.group_by,
        "seed": experiment.seed,
        "normalization": normalization,
    }


def _config_hash(experiment: Experiment, normalization: str) -> str:
    return stable_hash(_stored_config(experiment, normalization))


def _plain_metric(value) -> str:
    if value is None:
        return "n/a"
    try:
        return f"{float(value):.3f}"
    except (TypeError, ValueError):
        return "n/a"


def _log(experiment_id: int, message: str, level: str = "INFO") -> None:
    db.session.add(
        ExperimentLog(
            experiment_id=experiment_id,
            level=level,
            message=message,
            created_at=utcnow(),
        )
    )


def _required_int(payload: dict, field: str, aliases: tuple[str, ...] = ()) -> int:
    raw = payload.get(field)
    if raw in (None, ""):
        for alias in aliases:
            if payload.get(alias) not in (None, ""):
                raw = payload.get(alias)
                break
    if raw in (None, ""):
        raise ExperimentError(f"{field} is required.")
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ExperimentError(f"{field} must be an integer.") from exc


def _bounded_int(value, default: int, low: int, high: int, field: str) -> int:
    if value in (None, ""):
        value = default
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ExperimentError(f"{field} must be an integer.") from exc
    if not low <= number <= high:
        raise ExperimentError(f"{field} must be between {low} and {high}.")
    return number


def _safe_token(value: str) -> str:
    cleaned = "".join(character if character.isalnum() or character in {".", "_", "-"} else "_" for character in value)
    return cleaned.strip("._") or "model"
