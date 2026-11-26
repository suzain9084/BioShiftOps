"""Read a normalized subject folder. This stage does not know about Drive or manifests."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import httpx

from dataset_service.service.errors import DatasetError
from dataset_service.service.hashing import sha256_file


def read_normalized_subject(folder: Path, canonical: str) -> list[dict]:
    if not str(canonical).strip():
        raise DatasetError("Normalized subject is missing its canonical id.")
    meta_path = folder / "meta.json"
    if not meta_path.is_file():
        raise DatasetError("Normalized subject is missing meta.json.")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetError("Normalized meta.json is not valid JSON.") from exc
    if not isinstance(meta, dict):
        raise DatasetError("Normalized meta.json must be an object.")
    rates = meta.get("sampling_rates") if isinstance(meta.get("sampling_rates"), dict) else {}
    rows = []
    for path in sorted(folder.glob("*.csv")):
        if path.parent.resolve() != folder.resolve():
            continue
        with path.open("r", encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle), None)
            count = sum(1 for row in csv.reader(handle) if row and any(cell.strip() for cell in row))
        if not header or header[0] not in {"time_sec", "timestamp"} or len(header) < 2:
            raise DatasetError(f"Normalized signal '{path.name}' cannot be ingested.")
        rows.append(
            {
                "signal_name": path.stem,
                "file_name": path.name,
                "file_path": str(path),
                "sampling_frequency": rates.get(path.stem),
                "timestamp_column": header[0],
                "value_column": header[1] if len(header) == 2 else ",".join(header[1:]),
                "checksum": sha256_file(path),
                "n_rows": count,
                "file_size": path.stat().st_size,
            }
        )
    if not rows:
        raise DatasetError("Normalized subject has no signal files.")
    return rows


def notify_platform(dataset_id: int, normalized_root: Path, canonical_ids: list[str]) -> None:
    """Optional handoff. ingest_dataset reads this directory and nothing about Drive."""
    url = (os.getenv("INGESTION_URL") or "").strip()
    if not url:
        return
    try:
        response = httpx.post(
            url,
            json={
                "dataset_id": dataset_id,
                "storage_path": str(normalized_root),
                "subjects": canonical_ids,
            },
            timeout=60,
        )
    except httpx.HTTPError as exc:
        raise DatasetError("The ingestion pipeline could not be reached.", 502) from exc
    if response.status_code >= 400:
        raise DatasetError("The ingestion pipeline rejected the normalized dataset.", 502)
