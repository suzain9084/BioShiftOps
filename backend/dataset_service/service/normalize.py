"""Copy one subject folder into the application tree. Drive files are already in that shape."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from dataset_service.service.errors import DatasetError
from dataset_service.service.local_layout import subject_record
from dataset_service.service.storage import dataset_dir, promote, raw_file, staging_dir


def normalize_subject(dataset_id: int, canonical: str, original: str, plan: dict, destination: Path) -> dict:
    staging = staging_dir(dataset_id, canonical)
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        document, copied = _copy_subject_metadata(dataset_id, original, plan, staging)
        for signal in plan["signals"]:
            if not signal.get("present"):
                continue
            filename = Path(signal["path"]).name
            source = raw_file(dataset_id, signal["path"])
            if not source.is_file():
                raise DatasetError(f"Raw signal file is missing: {filename}")
            shutil.copyfile(source, staging / filename)
            rate = signal.get("sampling_frequency")
            if not copied and isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate > 0:
                document.setdefault("sampling_rates", {})[Path(filename).stem] = rate
        if not copied:
            (staging / "meta.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
        (staging / ".source_subject").write_text(original, encoding="utf-8")
        _validate_staging(staging, document)
        promote(staging, destination)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
    return document


def write_dataset_record(dataset_id: int, document: dict) -> None:
    """Store dataset-wide experimental metadata once, outside the subject folders."""
    folder = dataset_dir(dataset_id)
    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset_id": str(dataset_id),
        "metadata": document.get("metadata") or {},
    }
    (folder / "dataset.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _copy_subject_metadata(dataset_id: int, original: str, plan: dict, staging: Path) -> tuple[dict, bool]:
    """Keep the subject meta.json when Drive already stores the application file."""
    relative = str((plan.get("metadata") or {}).get("path") or "")
    if not relative:
        for item in plan.get("files") or []:
            if str(item.get("name") or "").lower() == "meta.json" and item.get("relative_path"):
                relative = str(item["relative_path"])
                break
    if relative:
        source = raw_file(dataset_id, relative)
        if not source.is_file():
            raise DatasetError(f"Raw metadata file is missing: {relative}")
        shutil.copyfile(source, staging / "meta.json")
        return _read_metadata(dataset_id, relative), True
    _folder, document = subject_record(original, _source_metadata(dataset_id, plan))
    return document, False


def _source_metadata(dataset_id: int, plan: dict) -> dict:
    """Use a source JSON file when the plan has one, otherwise the shared target value."""
    metadata = plan.get("metadata") or {}
    relative_path = str(metadata.get("path") or "")
    if relative_path:
        return _read_metadata(dataset_id, relative_path)
    source = {}
    for key in ("schema_mapping",):
        if key in metadata:
            source[key] = metadata[key]
    target = metadata.get("target")
    if target:
        source[target] = metadata.get("target_value")
    return source


def _read_metadata(dataset_id: int, relative_path: str) -> dict:
    path = raw_file(dataset_id, relative_path)
    if not path.is_file():
        raise DatasetError(f"Raw metadata file is missing: {relative_path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise DatasetError(f"Metadata '{relative_path}' is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise DatasetError(f"Metadata '{relative_path}' must be a JSON object.")
    return payload


def _validate_staging(staging: Path, document: dict) -> None:
    meta_path = staging / "meta.json"
    if not meta_path.is_file():
        raise DatasetError("Normalized subject is missing meta.json.")
    loaded = json.loads(meta_path.read_text(encoding="utf-8"))
    if loaded.get("participant") != document["participant"]:
        raise DatasetError("Normalized metadata participant does not match.")
    for path in staging.glob("*.csv"):
        if path.stat().st_size == 0:
            raise DatasetError(f"Normalized signal '{path.name}' is missing.")
        with path.open("r", encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle), None)
        if not header or str(header[0]).lower() not in {"time", "time_sec", "timestamp", "t", "sec"} or len(header) < 2:
            raise DatasetError(f"Normalized signal '{path.name}' has an unexpected header.")
