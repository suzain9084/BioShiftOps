"""Score whether a synchronized dataset is usable, and recheck file bytes."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from dataset_service.db_utils.database import db
from dataset_service.model.dataset import Dataset, DatasetSubject, ManifestSnapshot, NormalizedSignal, QualityReport
from dataset_service.service.errors import DatasetError
from dataset_service.service.hashing import sha256_file
from dataset_service.service.platform import record_audit
from dataset_service.service.signals import canonical_aliases

QUALITY_WEIGHTS = {
    "missing": 0.2,
    "range": 0.2,
    "continuity": 0.2,
    "schema": 0.2,
    "integrity": 0.2,
}

_TIME_NAMES = {"time", "time_sec", "timestamp", "t", "sec"}


def assess_quality(owner: str, dataset_id: int) -> QualityReport:
    dataset = _owned(owner, dataset_id)
    subjects = (
        db.session.query(DatasetSubject)
        .filter_by(dataset_id=dataset.id)
        .filter(DatasetSubject.status != "removed")
        .order_by(DatasetSubject.canonical_subject_id.asc())
        .all()
    )
    signals = db.session.query(NormalizedSignal).filter_by(dataset_id=dataset.id).all()
    if not subjects or not any(subject.status == "ingested" for subject in subjects):
        raise DatasetError("Synchronize the dataset before running validation.")
    aliases = canonical_aliases(dataset)
    expected = _expected_signals(dataset, aliases, signals)
    by_subject: dict[int, list[NormalizedSignal]] = {}
    for signal in signals:
        by_subject.setdefault(signal.subject_id, []).append(signal)

    issues = []
    missing = 0
    schema_issues = 0
    range_issues = 0
    gap_files = 0
    changed = 0
    expected_file_count = 0

    for subject in subjects:
        subject_signals = by_subject.get(subject.id, [])
        present = {_signal_key(signal, aliases) for signal in subject_signals}
        present.discard("")
        for modality in expected:
            expected_file_count += 1
            if modality not in present:
                missing += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": modality,
                        "code": "missing_file",
                        "message": f"{modality} was not found for {subject.original_subject_id}",
                    }
                )
        for signal in subject_signals:
            canonical = _canonical(signal, aliases)
            path = Path(signal.file_path) if signal.file_path else None
            if path is None or not path.is_file():
                signal.integrity_status = "MISSING"
                changed += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": signal.signal_name,
                        "code": "missing_on_disk",
                        "message": "Registered file is no longer on disk",
                    }
                )
                continue
            current = sha256_file(path)
            if signal.checksum and current != signal.checksum:
                signal.integrity_status = "CHANGED"
                changed += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": signal.signal_name,
                        "code": "checksum_mismatch",
                        "message": "File bytes differ from the registered checksum",
                    }
                )
            else:
                signal.integrity_status = "OK"
            if signal.n_rows is not None and signal.n_rows == 0:
                schema_issues += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": signal.signal_name,
                        "code": "empty_file",
                        "message": "This recording has no samples",
                    }
                )
                continue
            times, values = _load_signal(path)
            if len(times) == 0:
                schema_issues += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": signal.signal_name,
                        "code": "malformed_metadata",
                        "message": "The samples in this file could not be read",
                    }
                )
                continue
            estimated = estimate_sampling_rate(times)
            declared = _declared_rate(signal)
            if declared and estimated and len(times) >= 20:
                relative = abs(estimated - declared) / declared
                if relative > 0.25:
                    schema_issues += 1
                    issues.append(
                        {
                            "subject": subject.original_subject_id,
                            "signal": signal.signal_name,
                            "code": "wrong_sampling_rate",
                            "message": (
                                f"Samples arrive at about {estimated:.1f} Hz, "
                                f"while the recording lists {declared:g} Hz"
                            ),
                        }
                    )
            if gap_fraction(times) > 0.02:
                gap_files += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": signal.signal_name,
                        "code": "signal_gap",
                        "message": "Timestamps jump often enough to interrupt this recording",
                    }
                )
            problem = _range_problem(canonical or None, np.asarray(values, dtype=float))
            if problem:
                code, message = problem
                range_issues += 1
                issues.append(
                    {
                        "subject": subject.original_subject_id,
                        "signal": signal.signal_name,
                        "code": code,
                        "message": message,
                    }
                )

    file_count = max(len(signals), 1)
    expected_file_count = max(expected_file_count, 1)
    missing_rate = missing / expected_file_count
    components = {
        "missing": float(max(0.0, 1.0 - missing_rate)),
        "range": float(max(0.0, 1.0 - range_issues / file_count)),
        "continuity": float(max(0.0, 1.0 - gap_files / file_count)),
        "schema": float(max(0.0, 1.0 - schema_issues / file_count)),
        "integrity": float(max(0.0, 1.0 - changed / file_count)),
    }
    overall = float(sum(QUALITY_WEIGHTS[name] * components[name] for name in QUALITY_WEIGHTS))
    if changed or missing_rate > 0.5 or overall < 0.75:
        status = "FAIL"
    elif (
        missing_rate > 0.05
        or components["range"] < 0.95
        or components["continuity"] < 0.95
        or components["schema"] < 0.95
        or overall < 0.9
    ):
        status = "WARNING"
    else:
        status = "PASS"
    summary = {
        "files_expected": expected_file_count,
        "files_available": len(signals),
        "missing": missing,
        "missing_rate": float(missing_rate),
        "schema_violations": schema_issues,
        "timestamp_issues": gap_files,
        "range_issues": range_issues,
        "checksum_changes": changed,
        "subjects": len(subjects),
        "weights": QUALITY_WEIGHTS,
    }
    report = QualityReport(
        dataset_id=dataset.id,
        owner_user_id=str(owner or dataset.owner_user_id or ""),
        overall_score=overall,
        status=status,
        components_json=components,
        issues_json=issues[:300],
        summary_json=summary,
    )
    db.session.add(report)
    record_audit(
        owner or dataset.owner_user_id,
        "DATA_VALIDATED",
        "dataset",
        dataset.id,
        {"status": status, "score": overall},
    )
    db.session.commit()
    db.session.refresh(report)
    return report


def latest_quality(owner: str, dataset_id: int) -> QualityReport:
    dataset = _owned(owner, dataset_id)
    report = (
        db.session.query(QualityReport)
        .filter_by(dataset_id=dataset.id)
        .order_by(QualityReport.id.desc())
        .first()
    )
    if report is None:
        raise DatasetError("No quality report yet. Run validation first.", 404)
    return report


def verify_integrity(owner: str, dataset_id: int) -> dict:
    dataset = _owned(owner, dataset_id)
    changed = []
    missing = []
    signals = db.session.query(NormalizedSignal).filter_by(dataset_id=dataset.id).all()
    for signal in signals:
        path = Path(signal.file_path) if signal.file_path else None
        if path is None or not path.is_file():
            signal.integrity_status = "MISSING"
            missing.append(signal.signal_name)
            continue
        current = sha256_file(path)
        if signal.checksum and current != signal.checksum:
            signal.integrity_status = "CHANGED"
            changed.append({"file": signal.file_path, "signal": signal.signal_name, "registered": signal.checksum, "current": current})
        else:
            signal.integrity_status = "OK"
    action = "INTEGRITY_MISMATCH" if changed or missing else "INTEGRITY_VERIFIED"
    record_audit(
        owner or dataset.owner_user_id,
        action,
        "dataset",
        dataset.id,
        {"changed": len(changed), "missing": len(missing)},
    )
    db.session.commit()
    return {"ok": not changed and not missing, "changed": changed, "missing": missing}


def estimate_sampling_rate(times: np.ndarray) -> float | None:
    if times is None or len(times) < 3:
        return None
    dt = np.diff(times.astype(float))
    dt = dt[np.isfinite(dt) & (dt > 0)]
    if len(dt) == 0:
        return None
    median = float(np.median(dt))
    if median <= 0:
        return None
    return float(1.0 / median)


def count_gaps(times: np.ndarray, factor: float = 3.0) -> int:
    if times is None or len(times) < 3:
        return 0
    dt = np.diff(times.astype(float))
    dt = dt[np.isfinite(dt) & (dt > 0)]
    if len(dt) == 0:
        return 0
    median = float(np.median(dt))
    if median <= 0:
        return 0
    return int(np.sum(dt > factor * median))


def gap_fraction(times: np.ndarray, factor: float = 3.0) -> float:
    """Share of intervals that are long enough to count as a dropout."""
    if times is None or len(times) < 3:
        return 0.0
    dt = np.diff(times.astype(float))
    dt = dt[np.isfinite(dt) & (dt > 0)]
    if len(dt) == 0:
        return 0.0
    median = float(np.median(dt))
    if median <= 0:
        return 0.0
    return float(np.mean(dt > factor * median))


def _range_problem(canonical: str | None, values: np.ndarray) -> tuple[str, str] | None:
    flat = np.ravel(values) if values.size else np.array([])
    if flat.size == 0:
        return None
    finite = np.isfinite(flat)
    if float(np.mean(~finite)) > 0.01:
        return "non_finite_values", "More than 1% of samples are missing or not numbers"
    clean = flat[finite]
    if len(clean) < 5:
        return None
    if canonical == "physio.hr" and float(np.mean((clean < 25) | (clean > 220))) > 0.05:
        return "heart_rate_out_of_range", "Heart rate stays outside 25–220 bpm for many samples"
    if canonical == "physio.temperature" and float(np.mean((clean < 28) | (clean > 42))) > 0.05:
        return "temperature_out_of_range", "Temperature stays outside 28–42 °C for many samples"
    std = float(np.std(clean))
    if std > 0 and float(np.mean(np.abs((clean - np.mean(clean)) / std) > 8)) > 0.01:
        return "extreme_value", "A noticeable share of values are extreme outliers"
    return None


def _owned(owner: str, dataset_id: int) -> Dataset:
    dataset = db.session.get(Dataset, int(dataset_id))
    if dataset is None or (owner and str(dataset.owner_user_id) != str(owner)):
        raise DatasetError("Dataset not found.", 404)
    return dataset


def _canonical(signal: NormalizedSignal, aliases: dict[str, str]) -> str:
    return aliases.get(str(signal.signal_name or "").strip().lower(), "")


def _signal_key(signal: NormalizedSignal, aliases: dict[str, str]) -> str:
    return _canonical(signal, aliases) or str(signal.signal_name or "").strip()


def _expected_signals(dataset: Dataset, aliases: dict[str, str], signals: list[NormalizedSignal]) -> list[str]:
    """Signals a complete subject should contain.

    An explicit manifest list is required as written. Otherwise a subject is
    incomplete only when it lacks a signal that this dataset actually recorded.
    Unused names in the schema mapping are not treated as missing files.
    """
    document = _manifest(dataset)
    metadata = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    explicit = metadata.get("expected_signals")
    if isinstance(explicit, list):
        names = []
        for item in explicit:
            text = str(item).strip()
            if not text:
                continue
            names.append(aliases.get(text.lower(), text))
        if names:
            return names
    observed = []
    seen = set()
    for signal in signals:
        key = _signal_key(signal, aliases)
        if key and key not in seen:
            seen.add(key)
            observed.append(key)
    return observed


def _manifest(dataset: Dataset) -> dict:
    if not dataset.active_manifest_id:
        return {}
    snapshot = db.session.get(ManifestSnapshot, dataset.active_manifest_id)
    if snapshot is None or not isinstance(snapshot.document_json, dict):
        return {}
    return snapshot.document_json


def _declared_rate(signal: NormalizedSignal) -> float | None:
    if signal.sampling_frequency in (None, ""):
        return None
    try:
        rate = float(signal.sampling_frequency)
    except (TypeError, ValueError):
        return None
    if rate <= 0:
        return None
    return rate


def _load_signal(path: Path) -> tuple[np.ndarray, np.ndarray]:
    if not path.is_file() or path.stat().st_size == 0:
        return np.array([]), np.array([])
    frame = pd.read_csv(path)
    if frame.empty:
        return np.array([]), np.array([])
    columns = list(frame.columns)
    time_candidates = [column for column in columns if str(column).lower() in _TIME_NAMES]
    if time_candidates:
        times = pd.to_numeric(frame[time_candidates[0]], errors="coerce").to_numpy(dtype=float)
        value_frame = frame.drop(columns=[time_candidates[0]])
    else:
        value_frame = frame
        times = np.arange(len(frame), dtype=float)
    numeric = value_frame.apply(pd.to_numeric, errors="coerce")
    values = numeric.to_numpy(dtype=float)
    if values.ndim == 2 and values.shape[1] == 1:
        values = values[:, 0]
    finite_time = np.isfinite(times)
    return times[finite_time], values[finite_time]
