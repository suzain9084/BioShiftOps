"""Versioned preprocessing, cached features, and cache reports."""

from __future__ import annotations

import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

from feature_service.db_utils.database import data_dir, db
from feature_service.model.feature import FeatureArtifact, PipelineVersion
from feature_service.service.analytics import correlation, distribution, feature_columns, overview
from feature_service.service.constants import CODE_VERSION, DEFAULT_PIPELINE, PERTURBATIONS
from feature_service.service.errors import FeatureError
from feature_service.service.features import extract_window_features, feature_names
from feature_service.service.hashing import sha256_file, stable_hash
from feature_service.service.importance import feature_importance
from feature_service.service.signals import load_signal_csv, moving_average, perturb_signal, window_starts
from feature_service.service import sources


def pipeline_hash(config: dict) -> str:
    return stable_hash({"code_version": CODE_VERSION, "config": config})


class FeatureStore:
    def create_pipeline(self, owner: str, payload: dict) -> PipelineVersion:
        config = payload.get("config") or DEFAULT_PIPELINE
        if not isinstance(config, dict):
            raise FeatureError("config must be an object.")
        name = (payload.get("name") or config.get("pipeline_name") or "physio_standard").strip()
        if not name:
            raise FeatureError("Pipeline name is required.")
        version = (payload.get("version") or "").strip()
        if not version:
            count = db.session.query(PipelineVersion).filter_by(owner_user_id=owner, name=name).count() + 1
            version = f"v{count}"
        if db.session.query(PipelineVersion).filter_by(owner_user_id=owner, name=name, version=version).first():
            raise FeatureError("That pipeline version already exists.", 409)
        normalized = _normalize_config(name, config)
        row = PipelineVersion(
            owner_user_id=owner,
            name=name,
            version=version,
            config_json=normalized,
            code_version=CODE_VERSION,
            pipeline_hash=pipeline_hash(normalized),
        )
        db.session.add(row)
        db.session.commit()
        db.session.refresh(row)
        from feature_service.service.report import report_audit

        report_audit(
            owner,
            "PIPELINE_CREATED",
            "pipeline_version",
            row.id,
            {"name": row.name, "version": row.version},
        )
        return row

    def list_pipelines(self, owner: str) -> list[PipelineVersion]:
        return (
            db.session.query(PipelineVersion)
            .filter_by(owner_user_id=owner)
            .order_by(PipelineVersion.id.desc())
            .all()
        )

    def get_pipeline(self, owner: str, pipeline_id: int) -> PipelineVersion:
        row = db.session.get(PipelineVersion, int(pipeline_id))
        if row is None or row.owner_user_id != owner:
            raise FeatureError("Pipeline not found.", 404)
        return row

    def list_artifacts(self, owner: str, dataset_id: int | None, pipeline_id: int | None) -> list[FeatureArtifact]:
        query = db.session.query(FeatureArtifact).filter_by(owner_user_id=owner)
        if dataset_id is not None:
            query = query.filter_by(dataset_id=int(dataset_id))
        if pipeline_id is not None:
            query = query.filter_by(pipeline_version_id=int(pipeline_id))
        return query.order_by(FeatureArtifact.id.desc()).all()

    def extract(self, owner: str, dataset_id: int, pipeline_id: int, *, use_cache: bool = True) -> dict:
        pipeline = self.get_pipeline(owner, pipeline_id)
        frame, info = self._build(owner, dataset_id, pipeline, perturbation=None, use_cache=use_cache)
        info["subjects"] = int(frame["subject_code"].nunique()) if "subject_code" in frame.columns else 0
        info["artifacts"] = self.list_artifacts(owner, dataset_id, pipeline.id)
        _report_extraction(owner, info)
        return info

    def cache_benefit(self, owner: str, dataset_id: int, pipeline_id: int) -> dict:
        pipeline = self.get_pipeline(owner, pipeline_id)
        _cold_frame, cold = self._build(owner, dataset_id, pipeline, perturbation=None, use_cache=False)
        _warm_frame, warm = self._build(owner, dataset_id, pipeline, perturbation=None, use_cache=True)
        speedup = cold["seconds"] / max(warm["seconds"], 1e-6)
        return {
            "uncached_seconds": cold["seconds"],
            "cached_seconds": warm["seconds"],
            "speedup": speedup,
            "cache": warm,
        }

    def perturb(self, owner: str, dataset_id: int, pipeline_id: int, perturbation: dict) -> dict:
        kind = str((perturbation or {}).get("kind") or "").strip()
        if kind not in PERTURBATIONS:
            raise FeatureError(f"Perturbation must be one of: {', '.join(PERTURBATIONS)}.")
        pipeline = self.get_pipeline(owner, pipeline_id)
        baseline, _base_info = self._build(owner, dataset_id, pipeline, perturbation=None, use_cache=True)
        started = time.perf_counter()
        perturbed, info = self._build(owner, dataset_id, pipeline, perturbation=perturbation, use_cache=False)
        compared = _compare_feature(baseline, perturbed, perturbation.get("feature"))
        missing = _missing_counts(perturbed)
        return {
            "kind": kind,
            "severity": float(perturbation.get("severity", 0.2)),
            "modality": perturbation.get("modality") or "",
            "rows": int(len(perturbed)),
            "subjects": int(perturbed["subject_code"].nunique()) if "subject_code" in perturbed.columns else 0,
            "seconds": time.perf_counter() - started,
            "cached": False,
            "cache_hits": info["cache_hits"],
            "cache_misses": info["cache_misses"],
            "missing_by_feature": missing,
            "compared": compared,
        }

    def overview(self, owner: str, dataset_id: int, pipeline_id: int) -> dict:
        frame, pipeline, dataset = self._frame(owner, dataset_id, pipeline_id)
        feature_set = (pipeline.config_json or {}).get("feature_set") or "physio_features_v4"
        return overview(frame, dataset, pipeline, feature_set)

    def distribution(self, owner: str, dataset_id: int, pipeline_id: int, feature: str) -> dict:
        if not feature:
            raise FeatureError("feature is required.")
        frame, _pipeline, _dataset = self._frame(owner, dataset_id, pipeline_id)
        if frame.empty:
            raise FeatureError("Extract features before exploring them.", 404)
        return distribution(frame, feature)

    def correlation(self, owner: str, dataset_id: int, pipeline_id: int, method: str, group: str) -> dict:
        frame, _pipeline, _dataset = self._frame(owner, dataset_id, pipeline_id)
        if frame.empty:
            return {"method": method or "pearson", "group": group, "features": [], "matrix": [], "message": "Extract features before comparing them."}
        return correlation(frame, method or "pearson", group or None)

    def importance(self, owner: str, dataset_id: int, pipeline_id: int) -> dict:
        frame, pipeline, _dataset = self._frame(owner, dataset_id, pipeline_id)
        feature_set = (pipeline.config_json or {}).get("feature_set") or ""
        return feature_importance(feature_columns(frame), feature_set)

    def _frame(self, owner: str, dataset_id: int, pipeline_id: int):
        pipeline = self.get_pipeline(owner, pipeline_id)
        dataset = sources.require_dataset(owner, dataset_id)
        artifacts = self.list_artifacts(owner, dataset_id, pipeline.id)
        frames = []
        for artifact in artifacts:
            path = Path(artifact.storage_path)
            if path.is_file():
                frames.append(pd.read_csv(path))
        frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        if not frame.empty and "subject_code" in frame.columns and "window_start" in frame.columns:
            frame = frame.sort_values(["subject_code", "window_start"]).reset_index(drop=True)
        return frame, pipeline, dataset

    def _build(self, owner: str, dataset_id: int, pipeline: PipelineVersion, perturbation: dict | None, use_cache: bool):
        dataset, subjects = sources.load_dataset(owner, dataset_id)
        if not subjects:
            raise FeatureError("Dataset has no normalized signals.")
        config = pipeline.config_json or {}
        feature_set = config.get("feature_set") or "physio_features_v4"
        columns = feature_names(config.get("signals") or [])
        frames = []
        hits = 0
        misses = 0
        started = time.perf_counter()
        try:
            for subject in subjects:
                path = _artifact_path(dataset["id"], subject["id"], pipeline.id, feature_set)
                cached = (
                    use_cache
                    and perturbation is None
                    and path.exists()
                    and db.session.query(FeatureArtifact)
                    .filter_by(
                        dataset_id=dataset["id"],
                        subject_id=subject["id"],
                        pipeline_version_id=pipeline.id,
                        feature_set_version=feature_set,
                    )
                    .first()
                )
                if cached:
                    frames.append(pd.read_csv(path))
                    hits += 1
                    continue
                rows = _rows_for_subject(subject, config, perturbation)
                frame = pd.DataFrame(rows)
                if frame.empty:
                    continue
                for column in columns:
                    if column not in frame.columns:
                        frame[column] = np.nan
                if perturbation is None:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    frame.to_csv(path, index=False)
                    _save_artifact(owner, dataset, subject, pipeline.id, feature_set, path, frame)
                    misses += 1
                frames.append(frame)
            if not frames:
                raise FeatureError("Feature extraction produced no windows. Check the window length and signal files.")
            table = pd.concat(frames, ignore_index=True)
            sort_columns = [column for column in ("participant", "subject_code", "window_start") if column in table.columns]
            if sort_columns:
                table = table.sort_values(sort_columns).reset_index(drop=True)
            info = {
                "dataset_id": dataset["id"],
                "dataset_name": dataset.get("name") or "",
                "dataset_version": dataset["version"],
                "pipeline_version_id": pipeline.id,
                "pipeline_name": pipeline.name,
                "pipeline_version": pipeline.version,
                "feature_set": feature_set,
                "cache_hits": hits,
                "cache_misses": misses,
                "seconds": time.perf_counter() - started,
                "rows": int(len(table)),
            }
            if perturbation is None:
                db.session.commit()
            return table, info
        except Exception:
            db.session.rollback()
            raise


def _normalize_config(name: str, config: dict) -> dict:
    window = config.get("window") or {}
    try:
        duration = float(window.get("duration_seconds", 0))
        overlap = float(window.get("overlap", 0))
    except (TypeError, ValueError) as exc:
        raise FeatureError("Window duration and overlap must be numbers.") from exc
    if duration <= 0:
        raise FeatureError("Window duration must be positive.")
    if not 0 <= overlap < 1:
        raise FeatureError("Overlap must be in the range [0, 1).")
    signals = []
    for item in config.get("signals") or []:
        text = str(item).strip()
        if text:
            signals.append(text)
    if not signals:
        raise FeatureError("Select at least one signal.")
    filter_cfg = config.get("filter") or {}
    normalization = config.get("normalization") or {}
    try:
        filter_window = int(filter_cfg.get("window_samples") or 1)
    except (TypeError, ValueError) as exc:
        raise FeatureError("Filter window must be an integer.") from exc
    return {
        "pipeline_name": name,
        "window": {"duration_seconds": duration, "overlap": overlap},
        "normalization": {"method": str(normalization.get("method") or "zscore")},
        "filter": {"method": str(filter_cfg.get("method") or "none"), "window_samples": filter_window},
        "signals": signals,
        "feature_set": str(config.get("feature_set") or "physio_features_v4").strip() or "physio_features_v4",
    }


def _report_extraction(owner: str, info: dict) -> None:
    from feature_service.service.report import report_audit, report_lineage

    snapshot = f"ds{info['dataset_id']}-p{info['pipeline_version_id']}-{info['feature_set']}"
    schema_id = f"ds{info['dataset_id']}"
    feature_title = f"Feature set {info['feature_set']}".strip()
    dataset_title = f"{info.get('dataset_name') or 'Dataset'} {info.get('dataset_version') or ''}".strip()
    schema_title = f"Schema mapping {info.get('dataset_version') or ''}".strip()
    pipeline_title = f"{info.get('pipeline_name') or 'Pipeline'} {info.get('pipeline_version') or ''}".strip()
    report_lineage(
        owner,
        "dataset",
        info["dataset_id"],
        "schema_mapping",
        schema_id,
        "mapped_by",
        parent_title=dataset_title,
        child_title=schema_title,
        parent_href=f"/datasets/{info['dataset_id']}",
        child_href=f"/datasets/{info['dataset_id']}",
    )
    report_lineage(
        owner,
        "schema_mapping",
        schema_id,
        "pipeline_version",
        info["pipeline_version_id"],
        "preprocessed_by",
        parent_title=schema_title,
        child_title=pipeline_title,
        parent_href=f"/datasets/{info['dataset_id']}",
        child_href="/pipelines",
    )
    report_lineage(
        owner,
        "pipeline_version",
        info["pipeline_version_id"],
        "feature_set",
        snapshot,
        parent_title=pipeline_title,
        child_title=feature_title,
        parent_href="/pipelines",
        child_href="/features",
    )
    for artifact in info.get("artifacts") or []:
        report_lineage(
            owner,
            "feature_set",
            snapshot,
            "feature_artifact",
            artifact.id,
            parent_title=feature_title,
            child_title=f"features {artifact.subject_code or artifact.id}",
            parent_href="/features",
            child_href="/features",
        )
    report_audit(
        owner,
        "FEATURES_EXTRACTED",
        "feature_set",
        snapshot,
        {
            "dataset_id": info["dataset_id"],
            "pipeline_version_id": info["pipeline_version_id"],
            "rows": info.get("rows"),
            "cache_hits": info.get("cache_hits"),
            "cache_misses": info.get("cache_misses"),
        },
    )


def _artifact_path(dataset_id: int, subject_id: int, pipeline_id: int, feature_set: str) -> Path:
    folder = data_dir() / "artifacts" / "features"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"ds{dataset_id}_s{subject_id}_p{pipeline_id}_{_safe_token(feature_set)}.csv"


def _safe_token(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    return cleaned or "features"


def _save_artifact(owner: str, dataset: dict, subject: dict, pipeline_id: int, feature_set: str, path: Path, frame: pd.DataFrame) -> None:
    artifact = (
        db.session.query(FeatureArtifact)
        .filter_by(
            dataset_id=dataset["id"],
            subject_id=subject["id"],
            pipeline_version_id=pipeline_id,
            feature_set_version=feature_set,
        )
        .one_or_none()
    )
    checksum = sha256_file(path)
    columns = list(frame.columns)
    if artifact is None:
        artifact = FeatureArtifact(
            owner_user_id=owner,
            dataset_id=dataset["id"],
            dataset_version=dataset["version"],
            subject_id=subject["id"],
            subject_code=subject["subject_code"],
            pipeline_version_id=pipeline_id,
            feature_set_version=feature_set,
            storage_path=str(path),
            checksum=checksum,
            n_rows=int(len(frame)),
            columns_json=columns,
        )
        db.session.add(artifact)
        return
    artifact.owner_user_id = owner
    artifact.dataset_version = dataset["version"]
    artifact.subject_code = subject["subject_code"]
    artifact.storage_path = str(path)
    artifact.checksum = checksum
    artifact.n_rows = int(len(frame))
    artifact.columns_json = columns


def _rows_for_subject(subject: dict, config: dict, perturbation: dict | None) -> list[dict]:
    requested = list(config.get("signals") or [])
    signals = _prepare_signals(subject, config, perturbation)
    if not signals:
        return []
    duration = 0.0
    for times, _values in signals.values():
        if len(times):
            duration = max(duration, float(np.nanmax(times)))
    window = float(config["window"]["duration_seconds"])
    overlap = float(config["window"].get("overlap", 0))
    starts = window_starts(duration, window, overlap) if duration >= window else []
    if not starts and duration >= window * 0.5:
        starts = [0.0]
    rows = []
    for start in starts:
        features = extract_window_features(signals, requested, start, start + window)
        if not np.any(np.isfinite(list(features.values()))):
            continue
        label = subject.get("label")
        rows.append(
            {
                "participant": subject["participant"],
                "subject_code": subject["subject_code"],
                "subject_id": subject["id"],
                "label": "" if label is None else label,
                "condition": subject.get("condition") or "",
                "cohort": subject.get("cohort") or "",
                "window_start": start,
                "window_end": start + window,
                **features,
            }
        )
    return rows


def _prepare_signals(subject: dict, config: dict, perturbation: dict | None) -> dict:
    kind = (perturbation or {}).get("kind") or "none"
    severity = float((perturbation or {}).get("severity", 0.2))
    modality = (perturbation or {}).get("modality")
    rng = np.random.default_rng(int((perturbation or {}).get("seed", 0)) + int(subject["id"]))
    filter_cfg = config.get("filter") or {}
    loaded = {}
    for name, file_path in subject["signals"].items():
        if name not in set(config.get("signals") or []):
            continue
        times, values = load_signal_csv(Path(file_path))
        if perturbation and kind not in {"none", "identical", ""}:
            perturbed = perturb_signal(
                times,
                values,
                kind=kind,
                severity=severity,
                rng=rng,
                modality=name,
                target_modality=modality,
            )
            if perturbed is None:
                continue
            times, values = perturbed
        if filter_cfg.get("method") == "moving_average":
            values = moving_average(values, int(filter_cfg.get("window_samples") or 5))
        loaded[name] = (times, values)
    return loaded


def _column_mean(frame: pd.DataFrame, name: str):
    if name not in frame.columns:
        return None
    values = pd.to_numeric(frame[name], errors="coerce").to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    if len(finite) == 0:
        return None
    return float(np.mean(finite))


def _compare_feature(baseline: pd.DataFrame, perturbed: pd.DataFrame, requested) -> dict:
    names = feature_columns(baseline)
    feature = str(requested or "").strip()
    if feature not in names:
        feature = next((name for name in ("physio.temperature__mean", "physio.bvp__mean", "physio.eda__mean") if name in names), names[0] if names else "")
    if not feature:
        return {}
    return {
        "feature": feature,
        "baseline_mean": _column_mean(baseline, feature),
        "perturbed_mean": _column_mean(perturbed, feature),
    }


def _missing_counts(frame: pd.DataFrame) -> dict:
    counts = {}
    for name in feature_columns(frame):
        values = pd.to_numeric(frame[name], errors="coerce").to_numpy(dtype=float)
        missing = int(len(values) - np.isfinite(values).sum())
        if missing:
            counts[name] = missing
    return counts
