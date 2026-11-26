"""Read a normalized signal CSV for plotting.

Multi-column files keep every value column. The response names those columns
channel-1, channel-2, and so on so the explorer can draw them together.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from dataset_service.db_utils.database import db
from dataset_service.model.dataset import Dataset, DatasetSubject, ManifestSnapshot, NormalizedSignal
from dataset_service.service.errors import DatasetError
from dataset_service.service.resolver import _canonical_lookup

_TIME_NAMES = {"time", "time_sec", "timestamp", "t", "sec"}
_MAX_ROWS = 5_000_000


def canonical_aliases(dataset: Dataset) -> dict[str, str]:
    """Map a source file stem to its application signal name."""
    if not dataset.active_manifest_id:
        return {}
    snapshot = db.session.get(ManifestSnapshot, dataset.active_manifest_id)
    if snapshot is None or not isinstance(snapshot.document_json, dict):
        return {}
    document = snapshot.document_json
    metadata = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    found = dict(_canonical_lookup(metadata))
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


def channel_count(value_column: str | None) -> int:
    parts = [part.strip() for part in str(value_column or "").split(",") if part.strip()]
    return max(1, len(parts))


def load_signal_series(dataset: Dataset, subject_id: int, signal: str, max_points: int) -> dict:
    subject = db.session.get(DatasetSubject, subject_id)
    if subject is None or subject.dataset_id != dataset.id or subject.status == "removed":
        raise DatasetError("Subject not found.", 404)
    aliases = canonical_aliases(dataset)
    row = _match_signal(dataset.id, subject.id, signal, aliases)
    if row is None:
        raise DatasetError("Signal not found for that subject.", 404)
    path = _signal_file(dataset, row.file_path)
    times, headers, columns = _read_csv(path)
    total = len(times)
    times, columns = _downsample(times, columns, max_points)
    canonical = aliases.get(str(row.signal_name).lower(), "")
    names = _channel_names(headers, canonical or row.signal_name)
    return {
        "dataset_id": dataset.id,
        "subject_id": subject.id,
        "original_subject_id": subject.original_subject_id,
        "canonical_subject_id": subject.canonical_subject_id,
        "condition": _condition(path, subject.original_subject_id),
        "signal_name": row.signal_name,
        "canonical_name": canonical,
        "sampling_frequency": row.sampling_frequency,
        "n_rows": total,
        "plotted_points": len(times),
        "time": times,
        "channels": [
            {"name": name, "column": header, "values": values}
            for name, header, values in zip(names, headers, columns)
        ],
    }


def _match_signal(dataset_id: int, subject_id: int, signal: str, aliases: dict[str, str]) -> NormalizedSignal | None:
    requested = signal.strip().lower()
    if not requested:
        return None
    rows = (
        db.session.query(NormalizedSignal)
        .filter_by(dataset_id=dataset_id, subject_id=subject_id)
        .order_by(NormalizedSignal.signal_name.asc())
        .all()
    )
    exact = []
    canonical = []
    for row in rows:
        stem = str(row.signal_name or "").strip().lower()
        file_stem = Path(str(row.file_name or "")).stem.lower()
        if requested in {stem, file_stem}:
            exact.append(row)
            continue
        mapped = aliases.get(stem, "")
        if mapped and mapped.lower() == requested:
            canonical.append(row)
    if exact:
        return exact[0]
    if canonical:
        return canonical[0]
    return None


def _signal_file(dataset: Dataset, file_path: str) -> Path:
    if not str(file_path or "").strip():
        raise DatasetError("Signal file is missing.", 404)
    path = Path(file_path).resolve()
    roots = []
    if dataset.normalized_storage_path:
        roots.append(Path(dataset.normalized_storage_path))
    from dataset_service.service.storage import dataset_dir

    roots.append(dataset_dir(dataset.id))
    if not any(_inside(path, root) for root in roots):
        raise DatasetError("Signal file is outside the dataset.", 404)
    if not path.is_file():
        raise DatasetError("Signal file is missing.", 404)
    return path


def _inside(path: Path, root: Path) -> bool:
    base = root.resolve()
    return path == base or base in path.parents


def _read_csv(path: Path) -> tuple[list[float], list[str], list[list[float | None]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header:
            raise DatasetError("Signal file has no samples.")
        header = [cell.strip() for cell in header]
        time_index = 0 if header[0].lower() in _TIME_NAMES else None
        value_indexes = [index for index in range(len(header)) if index != time_index]
        if not value_indexes:
            raise DatasetError("Signal file has no value columns.")
        headers = [header[index] or f"channel-{offset + 1}" for offset, index in enumerate(value_indexes)]
        times: list[float] = []
        columns: list[list[float | None]] = [[] for _ in value_indexes]
        for row_number, row in enumerate(reader, start=1):
            if row_number > _MAX_ROWS:
                raise DatasetError("Signal file is too long to plot.")
            if not row or not any(cell.strip() for cell in row):
                continue
            if time_index is None:
                stamp = float(len(times))
            else:
                stamp = _number(_cell(row, time_index))
                if stamp is None:
                    continue
            times.append(stamp)
            for offset, index in enumerate(value_indexes):
                columns[offset].append(_number(_cell(row, index)))
    if not times:
        raise DatasetError("Signal file has no samples.")
    finite = [index for index, column in enumerate(columns) if any(value is not None for value in column)]
    if not finite:
        raise DatasetError("Signal file has no numeric samples.")
    headers = [headers[index] for index in finite]
    columns = [columns[index] for index in finite]
    order = sorted(range(len(times)), key=lambda index: times[index])
    if order != list(range(len(times))):
        times = [times[index] for index in order]
        columns = [[column[index] for index in order] for column in columns]
    return times, headers, columns


def _channel_names(headers: list[str], single_name: str) -> list[str]:
    if len(headers) == 1:
        return [single_name]
    return [f"channel-{index}" for index in range(1, len(headers) + 1)]


def _downsample(
    times: list[float],
    columns: list[list[float | None]],
    max_points: int,
) -> tuple[list[float], list[list[float | None]]]:
    count = len(times)
    if count <= max_points:
        return times, columns
    buckets = max(1, max_points // 2)
    span = count / buckets
    chosen: list[int] = []
    for bucket in range(buckets):
        start = int(bucket * span)
        end = min(count, int((bucket + 1) * span))
        if end <= start:
            end = min(count, start + 1)
        low = start
        high = start
        low_value = None
        high_value = None
        for index in range(start, end):
            value = columns[0][index]
            if value is None:
                continue
            if low_value is None or value < low_value:
                low_value = value
                low = index
            if high_value is None or value > high_value:
                high_value = value
                high = index
        if low_value is None:
            low = start
            high = end - 1
        first, second = (low, high) if low <= high else (high, low)
        if not chosen or chosen[-1] != first:
            chosen.append(first)
        if second != first:
            chosen.append(second)
    if chosen[0] != 0:
        chosen.insert(0, 0)
    if chosen[-1] != count - 1:
        chosen.append(count - 1)
    if len(chosen) > max_points:
        stride = len(chosen) / max_points
        reduced = []
        for bucket in range(max_points):
            index = chosen[min(len(chosen) - 1, int(bucket * stride))]
            if not reduced or reduced[-1] != index:
                reduced.append(index)
        if reduced[-1] != chosen[-1]:
            reduced[-1] = chosen[-1]
        chosen = reduced
    return (
        [times[index] for index in chosen],
        [[column[index] for index in chosen] for column in columns],
    )


def _condition(path: Path, original: str) -> str:
    meta = path.parent / "meta.json"
    if meta.is_file():
        try:
            payload = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = None
        if isinstance(payload, dict):
            condition = str(payload.get("condition") or "").strip()
            if condition:
                return condition
    if "_" in original:
        return original.split("_", 1)[1]
    return ""


def _cell(row: list[str], index: int) -> str:
    if index >= len(row):
        return ""
    return row[index]


def _number(text: str) -> float | None:
    text = text.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value != value or value in {float("inf"), float("-inf")}:
        return None
    return value
