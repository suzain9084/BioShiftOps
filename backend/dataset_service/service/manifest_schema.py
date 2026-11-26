"""Manifest 2.0.

Registration stores a name, version, and description. The metadata object is
only the schema mapping from source signal names to application names.
Subject folders on Drive already contain meta.json and the signal CSVs.
"""

from __future__ import annotations

import json

MANIFEST_VERSION = "2.0"
METADATA_TEMPLATE = {
    "schema_mapping": {
        "source file name without .csv, such as bvp_signal": "canonical name: physio.bvp, physio.eda, physio.temperature, physio.acc, physio.hr, physio.ibi, neuro.eeg, neuro.fnirs, or behavior.eye",
    },
}

SCHEMA = {
    "manifest_version": MANIFEST_VERSION,
    "layout": {
        "root": "The selected Drive folder is the dataset. It matches data/raw/stress_resilience_2026.",
        "subjects": "Each direct child folder is one recording, such as P01_baseline or P01_stress, and contains meta.json plus the signal CSVs.",
        "signals": "Signal CSVs sit directly in the subject folder. Synchronization copies those files unchanged.",
        "local_storage": "After synchronization the same folders are stored at data/raw/<dataset name>/.",
    },
    "metadata": METADATA_TEMPLATE,
}


def issue(field: str, code: str, message: str, path: str | None = None, subject_id: str | None = None) -> dict:
    row = {"field": field, "code": code, "message": message, "path": path}
    if subject_id:
        row["subject_id"] = subject_id
    return row


def metadata_effect(document: dict) -> dict:
    """Fields whose change should renormalize subjects without implying a new download."""
    subjects = document.get("subjects") if isinstance(document.get("subjects"), list) else []
    source_ids = sorted(str(item.get("source_id") or "") for item in subjects if isinstance(item, dict))
    return {"metadata": document.get("metadata"), "subjects": source_ids}


def parse_experimental(payload: dict) -> tuple[dict | None, list[dict]]:
    """Return the experimental metadata the user is editing."""
    raw = payload.get("metadata")
    if raw is None and "manifest" in payload:
        manifest = payload.get("manifest")
        if isinstance(manifest, str):
            try:
                manifest = json.loads(manifest)
            except json.JSONDecodeError as exc:
                return None, [issue("metadata", "invalid_json", f"Metadata is not valid JSON: {exc.msg}")]
        if isinstance(manifest, dict) and isinstance(manifest.get("metadata"), dict) and "manifest_version" in manifest:
            raw = manifest["metadata"]
        else:
            raw = manifest
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            return None, [issue("metadata", "invalid_json", f"Metadata is not valid JSON: {exc.msg}")]
    if not isinstance(raw, dict):
        return None, [issue("metadata", "required", "Experimental metadata JSON is required.")]
    return raw, []


def fixed_metadata(document: dict) -> dict:
    """Store the metadata the user entered."""
    if not isinstance(document, dict):
        return {}
    return document


def build_manifest(payload: dict, metadata: dict, report: dict, existing_subjects: list | None = None) -> dict:
    name = str(payload.get("name") or "").strip() or "Dataset"
    version = str(payload.get("version") or "").strip() or "1.0.0"
    description = str(payload.get("description") or "").strip() or name
    layout = report.get("layout") or {}
    data_folder = layout.get("data_folder") or {}
    metadata_file = layout.get("metadata_document") or {}
    reserved = {
        str(item.get("source_id")): str(item.get("canonical_id"))
        for item in (existing_subjects or [])
        if isinstance(item, dict) and item.get("source_id") and item.get("canonical_id")
    }
    used = set(reserved.values())
    number = 1
    subjects = []
    for plan in sorted(report.get("subjects") or [], key=lambda item: item["original_subject_id"]):
        source_id = plan["original_subject_id"]
        canonical = reserved.get(source_id)
        if canonical is None:
            while True:
                canonical = f"S{number:02d}"
                number += 1
                if canonical not in used:
                    break
            reserved[source_id] = canonical
            used.add(canonical)
        subjects.append(
            {
                "source_id": source_id,
                "canonical_id": canonical,
                "drive_folder_id": plan.get("drive_folder_id") or "",
                "relative_path": plan["source_relative_path"],
                "files": plan.get("files") or [],
                "signals": [
                    {
                        "name": signal["name"],
                        "path": signal["path"],
                        "drive_file_id": signal.get("drive_id") or "",
                        "timestamp_column": signal["timestamp_column"],
                        "value_column": signal["value_column"],
                        "sampling_frequency_hz": signal["sampling_frequency"],
                        "canonical_name": signal.get("canonical_name") or "",
                    }
                    for signal in plan.get("signals") or []
                    if signal.get("present")
                ],
            }
        )
    extraction = payload.get("extraction") if isinstance(payload.get("extraction"), dict) else {}
    return {
        "manifest_version": MANIFEST_VERSION,
        "dataset": {"name": name, "version": version, "description": description},
        "source": {
            "provider": "google_drive",
            "root_folder_id": str(payload.get("drive_folder_id") or ""),
            "data_folder_id": data_folder.get("drive_id") or "",
            "metadata_file": {
                "drive_file_id": metadata_file.get("drive_id") or "",
                "name": metadata_file.get("name") or "",
                "relative_path": metadata_file.get("relative_path") or "",
                "mime_type": metadata_file.get("mime_type") or "",
                "modified": metadata_file.get("modified") or "",
                "checksum": metadata_file.get("checksum") or "",
            },
        },
        "subjects": subjects,
        "metadata": fixed_metadata(metadata),
        "extraction": {
            "model": extraction.get("model"),
            "extracted_at": extraction.get("extracted_at"),
            "unresolved_fields": list(extraction.get("unresolved_fields") or []),
            "warnings": list(extraction.get("warnings") or []),
            "provenance": list(extraction.get("provenance") or []),
        },
    }

