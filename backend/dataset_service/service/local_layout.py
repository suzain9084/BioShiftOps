"""Local dataset tree in the same shape as data/raw/stress_resilience_2026."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from dataset_service.db_utils.database import data_dir
from dataset_service.service.errors import DatasetError

_CONDITION_LABELS = {
    "stress": 1,
    "baseline": 0,
    "rest": 0,
    "non-stress": 0,
    "nonstress": 0,
}


def dataset_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", str(name or "").strip()).strip("_").lower()
    return slug or "dataset"


def local_dataset_dir(name: str, dataset_id: int) -> Path:
    """Return data/raw/<name>, leaving an existing unrelated folder untouched."""
    root = data_dir() / "raw"
    root.mkdir(parents=True, exist_ok=True)
    slug = dataset_slug(name)
    candidate = root / slug
    marker = candidate / ".dataset_id"
    owned = marker.is_file() and marker.read_text(encoding="utf-8").strip() == str(dataset_id)
    occupied = candidate.exists() and any(path.is_dir() and not path.name.startswith(".") for path in candidate.iterdir())
    if not owned and occupied:
        candidate = root / f"{slug}_{dataset_id}"
    candidate.mkdir(parents=True, exist_ok=True)
    (candidate / ".dataset_id").write_text(str(dataset_id), encoding="utf-8")
    return candidate


def subject_record(original: str, metadata: dict | None = None) -> tuple[str, dict]:
    """Folder name and the meta.json the main app reads for one subject recording."""
    source = str(original or "").strip()
    participant = source or "subject"
    condition = ""
    if "_" in participant:
        head, tail = participant.split("_", 1)
        if head and tail:
            participant = head
            condition = tail
    labels = {}
    if isinstance(metadata, dict):
        schema = metadata.get("schema_mapping") if isinstance(metadata.get("schema_mapping"), dict) else {}
        raw_labels = schema.get("labels") if isinstance(schema, dict) else None
        if isinstance(raw_labels, dict):
            labels = raw_labels
    label = _label_for(condition, labels)
    folder = _safe(f"{participant}_{condition}" if condition else participant)
    document = {
        "participant": participant,
        "condition": condition,
        "cohort": condition,
        "sampling_rates": {},
    }
    if label is not None:
        document["label"] = label
    return folder, document


def claim_subject_dir(root: Path, original: str, metadata: dict | None = None) -> Path:
    folder, _document = subject_record(original, metadata)
    path = _inside(root, folder)
    marker = path / ".source_subject"
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() not in {"", str(original)}:
        path = _inside(root, _safe(f"{folder}_{original}"))
    return path


def retire_subject_copies(root: Path, original: str, keep: Path | None = None) -> None:
    if not root.is_dir():
        return
    for child in root.iterdir():
        if not child.is_dir() or child.name.startswith("."):
            continue
        marker = child / ".source_subject"
        if not marker.is_file() or marker.read_text(encoding="utf-8").strip() != str(original):
            continue
        if keep is not None and child.resolve() == keep.resolve():
            continue
        shutil.rmtree(child)


def _label_for(condition: str, labels: dict) -> int | None:
    key = condition.strip().lower()
    if not key:
        return None
    for code, name in labels.items():
        if str(name).strip().lower() == key or str(code).strip().lower() == key:
            try:
                return int(code)
            except (TypeError, ValueError):
                return None
    return _CONDITION_LABELS.get(key)


def _safe(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    if not cleaned or cleaned in {".", ".."}:
        raise DatasetError("Subject folder name is not valid.")
    return cleaned


def _inside(root: Path, name: str) -> Path:
    base = root.resolve()
    path = (base / name).resolve()
    if path != base and base not in path.parents:
        raise DatasetError("Path escapes the local dataset.")
    return path
