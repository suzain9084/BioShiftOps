"""Local raw and normalized dataset directories."""

from __future__ import annotations

import shutil
from pathlib import Path, PurePosixPath

from dataset_service.db_utils.database import data_dir
from dataset_service.service.errors import DatasetError


def dataset_dir(dataset_id: int) -> Path:
    path = data_dir() / "datasets" / str(dataset_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def raw_dir(dataset_id: int) -> Path:
    path = dataset_dir(dataset_id) / "raw"
    path.mkdir(parents=True, exist_ok=True)
    return path


def normalized_dir(dataset_id: int) -> Path:
    path = dataset_dir(dataset_id) / "normalized"
    path.mkdir(parents=True, exist_ok=True)
    return path


def staging_dir(dataset_id: int, canonical: str) -> Path:
    return dataset_dir(dataset_id) / "staging" / _canonical(canonical)


def removed_dir(dataset_id: int, canonical: str) -> Path:
    return dataset_dir(dataset_id) / "removed" / _canonical(canonical)


def raw_file(dataset_id: int, relative_path: str) -> Path:
    root = raw_dir(dataset_id).resolve()
    path = (root / PurePosixPath(relative_path)).resolve()
    if path != root and root not in path.parents:
        raise DatasetError("Path escapes the dataset root.")
    return path


def normalized_subject_dir(dataset_id: int, canonical: str) -> Path:
    root = normalized_dir(dataset_id).resolve()
    path = (root / _canonical(canonical)).resolve()
    if path != root and root not in path.parents:
        raise DatasetError("Path escapes the normalized dataset.")
    return path


def retire_normalized(dataset_id: int, canonical: str) -> None:
    source = normalized_subject_dir(dataset_id, canonical)
    if not source.exists():
        return
    dest = removed_dir(dataset_id, canonical)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(dest))


def promote(staging: Path, final: Path) -> None:
    """Move a finished subject into place, restoring the previous folder on failure."""
    final.parent.mkdir(parents=True, exist_ok=True)
    previous = final.parent.parent / "previous" / final.name
    if previous.exists():
        shutil.rmtree(previous)
    previous.parent.mkdir(parents=True, exist_ok=True)
    moved = False
    if final.exists():
        shutil.move(str(final), str(previous))
        moved = True
    try:
        shutil.move(str(staging), str(final))
    except Exception:
        if moved and previous.exists() and not final.exists():
            shutil.move(str(previous), str(final))
        raise
    if previous.exists():
        shutil.rmtree(previous, ignore_errors=True)


def _canonical(canonical: str) -> str:
    if not canonical.startswith("S") or not canonical[1:].isdigit():
        raise DatasetError("Canonical subject id is not valid.")
    return canonical
