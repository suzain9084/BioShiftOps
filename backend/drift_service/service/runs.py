"""Compare two feature tables and decide whether a model still holds."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from drift_service.db_utils.database import db
from drift_service.model.drift import DriftMetric, DriftRun, ValidationRun
from drift_service.service.audit import audit, link
from drift_service.service.constants import (
    COMPARISON_SCENARIOS,
    DISCLAIMER,
    PERTURBATIONS,
    SCENARIO_ALIASES,
    SCENARIO_GROUPS,
    scenario_group,
)
from drift_service.service.errors import DriftError
from drift_service.service.measure import band, clip01, combine, decision, quality_drift, representation, schema_status
from drift_service.service.metrics import compare_vectors
from drift_service.service.perturb import perturb_frame
from drift_service.service.scoring import encode, load_estimator, macro_f1, positive_probabilities, refit_cohort
from drift_service.service.sources import latest_quality, load_feature_table, load_model, load_signal_samples, update_model_status


def run_drift(owner: str, payload: dict) -> DriftRun:
    scenario = _scenario(payload.get("scenario"))
    reference_id = _required_int(payload, "reference_dataset_version_id")
    pipeline_id = _required_int(payload, "pipeline_version_id")
    reference_snapshot = load_feature_table(owner, reference_id, pipeline_id)
    reference = reference_snapshot["frame"]
    model = _optional_model(owner, payload.get("model_version_id"))
    estimator = None
    trained_columns = None
    if model is not None:
        estimator, trained_columns = load_estimator(model["artifact_path"])
    columns = trained_columns or list(reference_snapshot["feature_columns"])
    if not columns:
        raise DriftError("Feature table has no feature columns.")
    reference = _align(reference, columns)

    perturbation = dict(payload.get("perturbation") or {})
    loss_definition = "model_resubstitution_versus_target"
    trained_reference_f1 = None
    target_version_id = reference_id
    signals = list(reference_snapshot["signals"])

    if scenario == "identical":
        target = reference.copy()
        loss_definition = "identical_resubstitution"
    elif scenario == "cross_dataset":
        target_id = payload.get("target_dataset_version_id")
        if target_id in (None, ""):
            raise DriftError("Cross-dataset drift requires a target dataset.")
        target_version_id = int(target_id)
        target_snapshot = load_feature_table(owner, target_version_id, pipeline_id)
        target = target_snapshot["frame"]
        loss_definition = "reference_model_versus_target"
    elif scenario == "cohort_split":
        reference, target = _cohort_split(reference)
        loss_definition = "retrained_on_reference_cohort"
        if estimator is not None:
            estimator, trained_reference_f1 = refit_cohort(estimator, reference, columns)
    elif scenario == "context_shift":
        reference, target = _condition_split(reference)
        loss_definition = "condition_slices_may_be_single_class"
    else:
        if scenario == "drop_modality" and not str(perturbation.get("modality") or "").strip():
            perturbation["modality"] = "physio.eda"
        perturbation["kind"] = scenario
        perturbation.setdefault("severity", 0.25)
        perturbation.setdefault("seed", 0)
        target = perturb_frame(reference, columns, perturbation)
        loss_definition = "clean_table_versus_perturbed_features"

    target = _align(target, columns)
    feature_rows = []
    ks_values = []
    for column in columns:
        compared = compare_vectors(reference[column], target[column])
        if compared["ks"] is None and compared["status"] == "HIGH":
            ks_values.append(1.0)
        elif compared["ks"] is not None:
            ks_values.append(compared["ks"])
        feature_rows.append((column, compared))
    feature_score = float(np.mean(ks_values)) if ks_values else None

    ref_report = latest_quality(owner, reference_id)
    tgt_report = latest_quality(owner, target_version_id)
    quality = quality_drift(ref_report, tgt_report)
    raw_rows, raw = _raw_drift(owner, scenario, reference_id, target_version_id, reference, target)
    encoded = None
    if estimator is not None:
        encoded = (encode(estimator, reference, columns), encode(estimator, target, columns))
    latent = representation(reference, target, columns, encoded=encoded)
    prediction = None
    prediction_score = None
    if estimator is not None:
        reference_probability = positive_probabilities(estimator, reference, columns)
        target_probability = positive_probabilities(estimator, target, columns)
        if reference_probability is not None and target_probability is not None:
            prediction = compare_vectors(reference_probability, target_probability)
            prediction_score = prediction["ks"]

    has_encoder = latent.get("source") == "encoder"
    components = {
        "quality": clip01(quality["score"]),
        "raw": clip01(raw.get("score")),
        "feature": clip01(feature_score),
        "latent": latent.get("score") if has_encoder else None,
        "prediction": clip01(prediction_score) if prediction_score is not None else None,
    }
    risk, weights = combine(components)
    feature_parts = _align_ks(_distribution_parts([compared for _name, compared in feature_rows]), components["feature"])
    raw_parts = raw.get("parts") or _align_ks(_distribution_parts([compared for _name, compared in raw_rows]), components["raw"])
    latent_parts = []
    if has_encoder:
        latent_parts = _align_ks(_distribution_parts(latent.get("dimensions") or []), components["latent"])
        centroid = _part("centroid", latent.get("centroid"))
        if centroid is not None:
            latent_parts.append(centroid)
    prediction_parts = _align_ks(_distribution_parts([prediction]) if prediction is not None else [], components["prediction"])
    breakdown = _breakdown(
        risk,
        weights,
        [
            ("quality", components["quality"], quality["parts"]),
            ("raw", components["raw"], raw_parts),
            ("feature", components["feature"], feature_parts),
            ("latent", components["latent"], latent_parts),
            ("prediction", components["prediction"], prediction_parts),
        ],
    )
    for block in breakdown["scores"]:
        if block["id"] == "quality":
            if quality.get("reference") is not None:
                block["reference"] = quality["reference"]
            if quality.get("target") is not None:
                block["target"] = quality["target"]
        elif block["id"] == "raw" and raw.get("note"):
            block["note"] = raw["note"]
        elif block["id"] == "latent" and latent.get("source"):
            block["source"] = latent["source"]
    reference_f1 = trained_reference_f1
    target_f1 = None
    if estimator is not None:
        if reference_f1 is None and scenario == "cross_dataset" and model is not None:
            reference_f1 = _metric(model["metrics"].get("f1_macro"))
        elif reference_f1 is None:
            reference_f1 = macro_f1(estimator, reference, columns)
        target_f1 = macro_f1(estimator, target, columns)
    drop = None
    if reference_f1 is not None and target_f1 is not None:
        drop = float(reference_f1 - target_f1)

    schema = schema_status(target, signals)
    label = decision(risk, drop, schema)
    summary = _plain(
        {
            "scenario": scenario,
            "purpose": scenario_group(scenario)["id"],
            "purpose_title": scenario_group(scenario)["title"],
            "purpose_question": scenario_group(scenario)["question"],
            "perturbation": perturbation if scenario in PERTURBATIONS else {},
            "loss_definition": loss_definition,
            "reference_f1": reference_f1,
            "target_f1": target_f1,
            "performance_loss": drop,
            "components": components,
            "drift_vector": {
                "quality": components["quality"],
                "raw": components["raw"],
                "feature": components["feature"],
                "latent": components["latent"],
                "prediction": components["prediction"],
            },
            "breakdown": breakdown,
            "representation_drift": components["latent"],
            "representation_source": latent.get("source"),
            "prediction_drift": components["prediction"],
            "quality_drift": components["quality"],
            "quality_reference": quality.get("reference"),
            "quality_target": quality.get("target"),
            "raw_drift": components["raw"],
            "feature_drift": components["feature"],
            "weights": weights,
            "schema_status": schema,
            "quality_status": (tgt_report or {}).get("status") or "UNKNOWN",
            "risk_score": risk,
            "risk_label": label,
            "n_reference": int(len(reference)),
            "n_target": int(len(target)),
            "pca": {"reference": latent.get("reference"), "target": latent.get("target")},
            "tsne": latent.get("tsne"),
            "disclaimer": DISCLAIMER,
        }
    )
    run = DriftRun(
        owner_user_id=str(owner),
        reference_dataset_version_id=reference_id,
        target_dataset_version_id=target_version_id,
        pipeline_version_id=pipeline_id,
        model_version_id=None if model is None else model["id"],
        scenario_name=scenario,
        overall_score=feature_score,
        risk_score=risk,
        risk_label=label,
        summary_json=summary,
    )
    db.session.add(run)
    db.session.flush()
    _store_metrics(run.id, feature_rows, raw_rows, components, prediction)
    audit(owner, "DRIFT_COMPUTED", "drift_run", run.id, {"scenario": scenario, "risk": label})
    db.session.commit()
    return db.session.get(DriftRun, run.id)


def validate_model(owner: str, model_version_id: int, target_dataset_version_id: int) -> ValidationRun:
    model = load_model(owner, model_version_id)
    audit(owner, "VALIDATION_STARTED", "model_version", model["id"], {"target_dataset_version_id": int(target_dataset_version_id)})
    db.session.commit()
    run = run_drift(
        owner,
        {
            "reference_dataset_version_id": model["dataset_id"],
            "target_dataset_version_id": int(target_dataset_version_id),
            "pipeline_version_id": model["pipeline_version_id"],
            "model_version_id": model["id"],
            "scenario": "cross_dataset",
        },
    )
    summary = run.summary_json or {}
    status = summary.get("risk_label") or "VALIDATED WITH WARNING"
    components = summary.get("components") or {}
    quality_state = summary.get("quality_status") or "UNKNOWN"
    validation = ValidationRun(
        owner_user_id=str(owner),
        model_version_id=model["id"],
        reference_dataset_version_id=model["dataset_id"],
        target_dataset_version_id=int(target_dataset_version_id),
        drift_run_id=run.id,
        schema_status=summary.get("schema_status") or "",
        quality_status=quality_state,
        reference_f1=summary.get("reference_f1"),
        target_f1=summary.get("target_f1"),
        performance_drop=summary.get("performance_loss"),
        risk_score=summary.get("risk_score"),
        status=status,
        report_json=_plain(
            {
                "model": f"{model['name']} {model['version']}".strip(),
                "reference_dataset_version_id": model["dataset_id"],
                "target_dataset_version_id": int(target_dataset_version_id),
                "feature_drift": band(components.get("feature")),
                "raw_drift": band(components.get("raw")),
                "representation_drift": band(components.get("latent")),
                "prediction_drift": band(components.get("prediction")),
                "quality_drift": band(components.get("quality")),
                "reference_macro_f1": summary.get("reference_f1"),
                "target_macro_f1": summary.get("target_f1"),
                "performance_drop": summary.get("performance_loss"),
                "status": status,
                "risk_score": summary.get("risk_score"),
                "weights": summary.get("weights"),
                "disclaimer": DISCLAIMER,
            }
        ),
    )
    db.session.add(validation)
    db.session.flush()
    link(
        owner,
        "model_version",
        model["id"],
        "validation",
        validation.id,
        parent_title=f"{model['name']} {model['version']}".strip(),
        child_title=f"Validation V{validation.id}",
        parent_href="/models",
        child_href="/validation",
    )
    if model["status"] != "ARCHIVED":
        update_model_status(owner, model["id"], status)
    action = "REVALIDATION_REQUIRED" if status == "REVALIDATION REQUIRED" else "VALIDATION_COMPLETED"
    audit(owner, action, "validation", validation.id, {"status": status})
    db.session.commit()
    return db.session.get(ValidationRun, validation.id)


def run_sweep(owner: str, payload: dict) -> dict:
    kind = str(payload.get("kind") or "gaussian_noise").strip()
    if kind not in PERTURBATIONS:
        raise DriftError("Sweep kind must be a controlled perturbation.")
    severities = payload.get("severities") or [0.05, 0.2, 0.5, 1.0]
    if not isinstance(severities, list) or not severities:
        raise DriftError("severities must be a list of numbers.")
    try:
        seed = int(payload.get("seed") or 0)
    except (TypeError, ValueError) as exc:
        raise DriftError("seed must be an integer.") from exc
    points = []
    for severity in severities:
        try:
            value = float(severity)
        except (TypeError, ValueError) as exc:
            raise DriftError("severities must be a list of numbers.") from exc
        run = run_drift(
            owner,
            {
                "reference_dataset_version_id": _required_int(payload, "dataset_version_id"),
                "pipeline_version_id": _required_int(payload, "pipeline_version_id"),
                "model_version_id": payload.get("model_version_id"),
                "scenario": kind,
                "perturbation": {
                    "severity": value,
                    "modality": payload.get("modality") or "physio.eda",
                    "seed": seed,
                },
            },
        )
        summary = run.summary_json or {}
        points.append(
            {
                "drift_run_id": run.id,
                "severity": value,
                "feature_drift": run.overall_score,
                "risk_score": run.risk_score,
                "performance_loss": summary.get("performance_loss"),
                "components": summary.get("components"),
                "risk_label": run.risk_label,
            }
        )
    return {"kind": kind, "points": points, "disclaimer": DISCLAIMER}


def list_runs(owner: str) -> list[DriftRun]:
    return db.session.query(DriftRun).filter_by(owner_user_id=str(owner)).order_by(DriftRun.id.desc()).all()


def get_run(owner: str, drift_id: int) -> DriftRun:
    row = db.session.get(DriftRun, int(drift_id))
    if row is None or row.owner_user_id != str(owner):
        raise DriftError("Drift run not found.", 404)
    return row


def metrics_for(run_id: int) -> list[DriftMetric]:
    return (
        db.session.query(DriftMetric)
        .filter_by(drift_run_id=int(run_id))
        .order_by(DriftMetric.id.asc())
        .all()
    )


def heatmap(owner: str) -> dict:
    runs = db.session.query(DriftRun).filter_by(owner_user_id=str(owner)).order_by(DriftRun.id.asc()).all()
    scenarios = []
    table: dict[str, dict] = {}
    for run in runs:
        label = run.scenario_name
        if run.scenario_name in PERTURBATIONS:
            severity = ((run.summary_json or {}).get("perturbation") or {}).get("severity")
            if severity is not None:
                label = f"{run.scenario_name}:{severity}"
        if label not in scenarios:
            scenarios.append(label)
        for metric in metrics_for(run.id):
            if metric.level != "feature":
                continue
            table.setdefault(metric.feature_name, {})[label] = metric.status
    features = [{"feature": name, "cells": cells} for name, cells in sorted(table.items(), key=lambda item: item[0])]
    groups = []
    for group in SCENARIO_GROUPS:
        labels = [label for label in scenarios if scenario_group(label)["id"] == group["id"]]
        if not labels:
            continue
        groups.append(
            {
                "id": group["id"],
                "title": group["title"],
                "question": group["question"],
                "scenarios": labels,
            }
        )
    return {"scenarios": scenarios, "groups": groups, "features": features}


def association(owner: str) -> dict:
    points = []
    for run in db.session.query(DriftRun).filter_by(owner_user_id=str(owner)).order_by(DriftRun.id.asc()).all():
        summary = run.summary_json or {}
        components = summary.get("components") or {}
        points.append(
            {
                "drift_run_id": run.id,
                "scenario": run.scenario_name,
                "purpose": scenario_group(run.scenario_name)["id"],
                "model_version_id": run.model_version_id,
                "feature_drift": components.get("feature"),
                "raw_drift": components.get("raw"),
                "latent_drift": components.get("latent"),
                "prediction_drift": components.get("prediction"),
                "quality_drift": components.get("quality"),
                "risk_score": run.risk_score,
                "performance_loss": summary.get("performance_loss"),
            }
        )
    usable = [point for point in points if point["performance_loss"] is not None]
    by_purpose = []
    for group in SCENARIO_GROUPS:
        group_points = [point for point in usable if point["purpose"] == group["id"]]
        by_purpose.append(
            {
                "id": group["id"],
                "title": group["title"],
                "question": group["question"],
                "spearman": _correlations(group_points),
            }
        )
    return {"points": points, "spearman": _correlations(usable), "by_purpose": by_purpose, "disclaimer": DISCLAIMER}


def robustness(owner: str) -> list[dict]:
    grouped: dict[int, list[float]] = {}
    names: dict[int, str] = {}
    statuses: dict[int, str] = {}
    query = db.session.query(DriftRun).filter_by(owner_user_id=str(owner)).filter(DriftRun.model_version_id.isnot(None))
    query = query.filter(DriftRun.scenario_name.in_(PERTURBATIONS))
    for run in query.all():
        loss = (run.summary_json or {}).get("performance_loss")
        if loss is None:
            continue
        grouped.setdefault(int(run.model_version_id), []).append(float(loss))
    rows = []
    for model_id, losses in grouped.items():
        if model_id not in names:
            try:
                model = load_model(owner, model_id)
            except DriftError:
                model = None
            names[model_id] = "" if model is None else f"{model['name']} {model['version']}".strip()
            statuses[model_id] = "" if model is None else model["status"]
        clipped = [min(1.0, max(-1.0, loss)) for loss in losses]
        rows.append(
            {
                "model_version_id": model_id,
                "model": names[model_id],
                "status": statuses[model_id],
                "n_scenarios": len(losses),
                "mean_performance_loss": float(np.mean(losses)),
                "robustness": 1.0 - float(np.mean(clipped)),
            }
        )
    return rows


def list_validations(owner: str) -> list[ValidationRun]:
    return (
        db.session.query(ValidationRun)
        .filter_by(owner_user_id=str(owner))
        .order_by(ValidationRun.id.desc())
        .all()
    )


def _store_metrics(run_id: int, feature_rows: list[tuple[str, dict]], raw_rows: list[tuple[str, dict]], components: dict, prediction: dict | None) -> None:
    ranked = sorted(feature_rows, key=lambda item: -(item[1]["ks"] if item[1]["ks"] is not None else -1))
    histogram_names = {name for name, _compared in ranked[:8]}
    for name, compared in feature_rows:
        details = {}
        if name in histogram_names and compared.get("histogram"):
            details["histogram"] = compared["histogram"]
        db.session.add(
            DriftMetric(
                drift_run_id=run_id,
                level="feature",
                feature_name=name,
                ks=compared["ks"],
                psi=compared["psi"],
                js_divergence=compared["js_divergence"],
                wasserstein=compared["wasserstein"],
                score=compared["score"] if compared["score"] is not None else (1.0 if compared["status"] == "HIGH" else None),
                status=compared["status"],
                details_json=details,
            )
        )
    for name, compared in raw_rows:
        db.session.add(
            DriftMetric(
                drift_run_id=run_id,
                level="raw",
                feature_name=name,
                ks=compared["ks"],
                psi=compared["psi"],
                js_divergence=compared["js_divergence"],
                wasserstein=compared["wasserstein"],
                score=compared["score"] if compared["score"] is not None else (1.0 if compared["status"] == "HIGH" else None),
                status=compared["status"],
                details_json={},
            )
        )
    for level, score in (
        ("raw", components["raw"]),
        ("latent", components["latent"]),
        ("prediction", components["prediction"]),
        ("quality", components["quality"]),
    ):
        db.session.add(
            DriftMetric(
                drift_run_id=run_id,
                level=level,
                feature_name="representation" if level == "latent" else level,
                ks=prediction["ks"] if level == "prediction" and prediction else None,
                psi=prediction["psi"] if level == "prediction" and prediction else None,
                js_divergence=prediction["js_divergence"] if level == "prediction" and prediction else None,
                wasserstein=prediction["wasserstein"] if level == "prediction" and prediction else None,
                score=score,
                status=band(score),
                details_json={"histogram": prediction.get("histogram")} if level == "prediction" and prediction else {},
            )
        )


# PSI of 0.25 and one reference standard deviation are treated as a full shift.
# Jensen–Shannon is divided by ln(2), its maximum for two distributions.
_PART_SCALES = {"ks": 1.0, "psi": 0.25, "js_divergence": float(np.log(2)), "wasserstein": 1.0}


def _align_ks(parts: list[dict], official) -> list[dict]:
    if official is None:
        return parts
    aligned = []
    for part in parts:
        if part.get("id") == "ks":
            aligned.append({**part, "score": official, "value": official})
        else:
            aligned.append(part)
    return aligned


def _raw_drift(owner: str, scenario: str, reference_id: int, target_id: int, reference: pd.DataFrame, target: pd.DataFrame) -> tuple[list, dict]:
    """Compare raw physiological variables. A feature-table probe leaves the recordings unchanged."""
    if scenario in PERTURBATIONS:
        return [], {
            "score": 0.0,
            "parts": [{"id": key, "score": 0.0, "value": 0.0} for key in _PART_SCALES],
            "note": "Raw recordings are unchanged. This scenario edits the feature table.",
        }
    try:
        reference_samples = load_signal_samples(owner, reference_id)
        target_samples = reference_samples if scenario == "identical" or int(reference_id) == int(target_id) else load_signal_samples(owner, target_id)
    except Exception:
        return [], {"score": None, "parts": []}
    if scenario == "cohort_split":
        reference_people = _people(reference)
        target_people = _people(target)
        reference_samples = [row for row in reference_samples if _matches_person(row, reference_people)]
        target_samples = [row for row in target_samples if _matches_person(row, target_people)]
    elif scenario == "context_shift":
        rest_name = _only_condition(reference)
        stress_name = _only_condition(target)
        reference_samples = [row for row in reference_samples if row["condition"] == rest_name]
        target_samples = [row for row in target_samples if row["condition"] == stress_name]
    reference_map = _pool_signals(reference_samples)
    target_map = _pool_signals(target_samples)
    names = sorted(set(reference_map) & set(target_map))
    rows = []
    ks_values = []
    for name in names:
        compared = compare_vectors(reference_map[name], target_map[name])
        if compared["ks"] is None and compared["status"] == "HIGH":
            ks_values.append(1.0)
        elif compared["ks"] is not None:
            ks_values.append(compared["ks"])
        rows.append((name, compared))
    if not rows:
        return [], {"score": None, "parts": []}
    return rows, {"score": float(np.mean(ks_values)) if ks_values else None, "parts": []}


def _pool_signals(samples: list[dict]) -> dict:
    pooled: dict[str, list] = {}
    for sample in samples:
        pooled.setdefault(sample["signal"], []).append(sample["values"])
    return {name: np.concatenate(parts) for name, parts in pooled.items() if parts}


def _matches_person(sample: dict, people: set[str]) -> bool:
    names = {str(sample.get("participant") or ""), str(sample.get("subject") or "")}
    names.discard("")
    return bool(names & people)


def _people(frame: pd.DataFrame) -> set[str]:
    column = "participant" if "participant" in frame.columns else "subject_code"
    if column not in frame.columns:
        return set()
    return {str(value) for value in frame[column].dropna().unique() if str(value).strip()}


def _only_condition(frame: pd.DataFrame) -> str:
    if "condition" not in frame.columns:
        return ""
    values = {str(value) for value in frame["condition"].dropna().unique() if str(value).strip()}
    if len(values) != 1:
        return ""
    return next(iter(values))


def _part(part_id: str, value) -> dict | None:
    score = clip01(None if value is None else float(value))
    if score is None:
        return None
    return {"id": part_id, "score": score, "value": score}


def _distribution_parts(rows: list[dict]) -> list[dict]:
    parts = []
    for key, scale in _PART_SCALES.items():
        scores = []
        raw = []
        for compared in rows:
            value = compared.get(key)
            missing = compared.get("status") == "HIGH" and compared.get("ks") is None
            if value is None or not np.isfinite(value):
                if missing:
                    scores.append(1.0)
                continue
            number = float(value)
            raw.append(number)
            scores.append(min(1.0, max(0.0, number / scale)))
        if not scores:
            continue
        part = {"id": key, "score": float(np.mean(scores))}
        if raw:
            part["value"] = float(np.mean(raw))
        parts.append(part)
    return parts


def _breakdown(overall, weights: dict, blocks: list[tuple]) -> dict:
    scores = []
    for score_id, score, parts in blocks:
        if score is None:
            continue
        block = {"id": score_id, "score": score, "parts": [part for part in parts if part]}
        weight = weights.get(score_id)
        if weight is not None:
            block["weight"] = weight
        scores.append(block)
    return {"overall": overall, "scores": scores}


def _cohort_split(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    column = "participant" if "participant" in frame.columns else "subject_code"
    if column not in frame.columns:
        raise DriftError("Cohort split needs a participant column.")
    people = sorted({str(value) for value in frame[column].dropna().unique() if str(value).strip()})
    if len(people) < 4:
        raise DriftError("Cohort split needs at least four participants.")
    cut = len(people) // 2
    reference_people = set(people[:cut])
    target_people = set(people[cut:])
    reference = frame[frame[column].astype(str).isin(reference_people)].copy()
    target = frame[frame[column].astype(str).isin(target_people)].copy()
    return reference, target


def _condition_split(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if "condition" not in frame.columns:
        raise DriftError("Condition split needs a condition column.")
    conditions = sorted({str(value) for value in frame["condition"].dropna().unique() if str(value).strip()})
    if len(conditions) < 2:
        raise DriftError("Condition split needs at least two experimental conditions.")
    preferred = [name for name in ("rest", "baseline") if name in conditions]
    rest_name = preferred[0] if preferred else conditions[0]
    stress_name = "stress" if "stress" in conditions else next(name for name in conditions if name != rest_name)
    reference = frame[frame["condition"].astype(str) == rest_name].copy()
    target = frame[frame["condition"].astype(str) == stress_name].copy()
    if reference.empty or target.empty:
        raise DriftError("Condition split needs rows in both conditions.")
    return reference, target


def _scenario(value) -> str:
    name = str(value or "cross_dataset").strip()
    name = SCENARIO_ALIASES.get(name, name)
    allowed = COMPARISON_SCENARIOS + PERTURBATIONS
    if name not in allowed:
        raise DriftError(
            "Scenario must be identical, cross_dataset, cohort_split, context_shift, "
            "gaussian_noise, missing_data, drop_modality, amplitude_scale, or resample."
        )
    return name


def _optional_model(owner: str, raw) -> dict | None:
    if raw in (None, ""):
        return None
    try:
        model_id = int(raw)
    except (TypeError, ValueError) as exc:
        raise DriftError("model_version_id must be an integer.") from exc
    return load_model(owner, model_id)


def _required_int(payload: dict, field: str) -> int:
    if payload.get(field) in (None, ""):
        raise DriftError(f"{field} is required.")
    try:
        return int(payload[field])
    except (TypeError, ValueError) as exc:
        raise DriftError(f"{field} must be an integer.") from exc


def _align(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    out = frame.copy()
    for column in columns:
        if column not in out.columns:
            out[column] = np.nan
    return out


def _metric(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number


def _correlations(usable: list[dict]) -> dict:
    fields = {
        "feature": "feature_drift",
        "raw": "raw_drift",
        "latent": "latent_drift",
        "prediction": "prediction_drift",
        "quality": "quality_drift",
        "risk": "risk_score",
    }
    return {
        name: _spearman([point[field] for point in usable], [point["performance_loss"] for point in usable])
        for name, field in fields.items()
    }


def _spearman(xs, ys) -> dict:
    pairs = [
        (float(x), float(y))
        for x, y in zip(xs, ys)
        if x is not None and y is not None and np.isfinite(x) and np.isfinite(y)
    ]
    if len(pairs) < 3:
        return {"rho": None, "p_value": None, "n": len(pairs)}
    rho, p_value = spearmanr([pair[0] for pair in pairs], [pair[1] for pair in pairs])
    return {
        "rho": None if rho is None or not np.isfinite(rho) else float(rho),
        "p_value": None if p_value is None or not np.isfinite(p_value) else float(p_value),
        "n": len(pairs),
    }


def _plain(value):
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if not np.isfinite(number) else number
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, np.ndarray):
        return _plain(value.tolist())
    return value
