"""Validate a Drive folder that already matches the application dataset tree.

The selected folder is the dataset root. Each direct child folder, such as
P01_stress, is one recording and contains meta.json plus signal CSVs.
Discovery uses the folder names already on Drive.
"""

from __future__ import annotations

from pathlib import Path

from dataset_service.service.manifest_schema import issue

NATIVE_PREFIX = "application/vnd.google-apps."
FOLDER_MIME = "application/vnd.google-apps.folder"


class Inventory:
    def __init__(self, nodes: list[dict]):
        self.nodes = list(nodes)
        grouped: dict[str, list[dict]] = {}
        for node in self.nodes:
            grouped.setdefault(node["relative_path"], []).append(node)
        self.duplicate_paths = sorted(path for path, rows in grouped.items() if len(rows) > 1)
        self.by_path = {path: rows[0] for path, rows in grouped.items() if len(rows) == 1}
        self.folders = {path: node for path, node in self.by_path.items() if node.get("is_folder")}
        self.files = {path: node for path, node in self.by_path.items() if not node.get("is_folder")}

    def direct_children(self, parent: str) -> list[dict]:
        prefix = f"{parent}/" if parent else ""
        depth = parent.count("/") + 1 if parent else 0
        rows = []
        for path, node in self.by_path.items():
            if path.count("/") != depth:
                continue
            if parent and not path.startswith(prefix):
                continue
            rows.append(node)
        return rows


def is_native(node: dict) -> bool:
    mime = str(node.get("mime_type") or "")
    return mime.startswith(NATIVE_PREFIX) and mime != FOLDER_MIME


def describe_layout(nodes: list[dict]) -> dict:
    """Inspect subject folders without reading file bodies."""
    inventory = Inventory(nodes)
    issues = []
    for path in inventory.duplicate_paths:
        issues.append(issue("drive", "ambiguous_path", f"More than one Drive item has the path '{path}'.", path))
    subjects, subject_issues = discover_subjects(inventory)
    issues.extend(subject_issues)
    return {
        "ok": not issues,
        "errors": issues,
        "folder_count": len(inventory.folders),
        "file_count": len(inventory.files),
        "layout": {
            "data_folder": None,
            "metadata_document": None,
        },
        "subjects": [
            {
                "source_id": item["original_subject_id"],
                "drive_folder_id": item["drive_folder_id"],
                "relative_path": item["source_relative_path"],
                "files": item["files"],
            }
            for item in subjects
        ],
    }


def discover_subjects(inventory: Inventory) -> tuple[list[dict], list[dict]]:
    """Subject folders are direct children of the selected Drive folder."""
    found = []
    issues: list[dict] = []
    for child in inventory.direct_children(""):
        if not child.get("is_folder"):
            continue
        subject_id = child["name"]
        if not subject_id or subject_id.startswith(".") or subject_id in {".", ".."}:
            continue
        if "/" in subject_id or "\\" in subject_id:
            issues.append(
                issue(
                    "layout.subjects",
                    "invalid_subject_id",
                    f"Subject id '{subject_id}' cannot be used as an identifier.",
                    child["relative_path"],
                    subject_id,
                )
            )
            continue
        files = []
        for node in inventory.direct_children(child["relative_path"]):
            if node.get("is_folder") or is_native(node):
                continue
            name = str(node.get("name") or "")
            if name.lower() == "meta.json" or name.lower().endswith(".csv"):
                files.append(_public_node(node))
        if not _is_subject_folder(files):
            continue
        found.append(
            {
                "original_subject_id": subject_id,
                "source_relative_path": child["relative_path"],
                "drive_folder_id": child.get("drive_id") or "",
                "files": files,
            }
        )
    if not found and not any(item["code"] == "invalid_subject_id" for item in issues):
        issues.append(
            issue(
                "layout.subjects",
                "no_subjects",
                "No subject folders were found. Each recording is a folder such as P01_stress containing meta.json and signal CSVs.",
            )
        )
    found.sort(key=lambda item: item["original_subject_id"])
    return found, issues


def _is_subject_folder(files: list[dict]) -> bool:
    names = [str(item.get("name") or "").lower() for item in files]
    return "meta.json" in names or any(name.endswith(".csv") for name in names)


def signal_definitions(metadata: dict) -> list[dict]:
    """Read either a legacy signal list or schema_mapping.signals.

    schema_mapping.signals uses the same idea as the app schema map:
    a dataset source name points at a canonical name such as physio.bvp.
    """
    if not isinstance(metadata, dict):
        return []
    direct = metadata.get("signals")
    if isinstance(direct, list) and any(isinstance(item, dict) and item.get("name") for item in direct):
        return [item for item in direct if isinstance(item, dict) and isinstance(item.get("name"), str) and item.get("name")]
    mapping = metadata.get("schema_mapping") if isinstance(metadata.get("schema_mapping"), dict) else {}
    canonicals = mapping.get("signals") if isinstance(mapping.get("signals"), dict) else {}
    files = mapping.get("files")
    listed = mapping.get("signals") if isinstance(mapping.get("signals"), list) else files
    definitions = []
    if isinstance(listed, list):
        for item in listed:
            if not isinstance(item, dict):
                continue
            name = item.get("source_name") or item.get("name")
            if not isinstance(name, str) or not name.strip() or " " in name:
                continue
            columns = item.get("columns") if isinstance(item.get("columns"), dict) else {}
            value = columns.get("value")
            value_columns = _named_columns(value)
            timestamp = columns.get("timestamp")
            canonical = item.get("canonical_name") or canonicals.get(name.strip()) or ""
            definitions.append(
                {
                    "name": name.strip(),
                    "file_name": item.get("file_name"),
                    "canonical_name": canonical if isinstance(canonical, str) else "",
                    "sampling_frequency_hz": item.get("sampling_frequency_hz"),
                    "timestamp_column": timestamp if isinstance(timestamp, str) and timestamp.strip() else None,
                    "value_column": value_columns[0] if value_columns else None,
                    "value_columns": value_columns,
                }
            )
    if definitions:
        return definitions
    if isinstance(canonicals, dict):
        for source, canonical in canonicals.items():
            name = str(source).strip()
            if not name or " " in name:
                continue
            definitions.append(
                {
                    "name": name,
                    "file_name": f"{name}.csv",
                    "canonical_name": canonical if isinstance(canonical, str) else "",
                }
            )
    return definitions


def validate_tree(document: dict, nodes: list[dict]) -> dict:
    metadata = document.get("metadata") if isinstance(document, dict) and "manifest_version" in document else document
    if not isinstance(metadata, dict):
        return {"ok": False, "errors": [issue("metadata", "required", "Experimental metadata JSON is required.")], "subjects": []}
    described = describe_layout(nodes)
    issues = list(described["errors"])
    inventory = Inventory(nodes)
    subjects, _discovery_issues = discover_subjects(inventory)
    plans = []
    signals = signal_definitions(metadata)
    for subject in subjects:
        if any(item.get("subject_id") == subject["original_subject_id"] for item in issues):
            continue
        plan, plan_issues = _resolve_subject(subject, signals, inventory, _canonical_lookup(metadata))
        issues.extend(plan_issues)
        if plan is not None:
            plans.append(plan)
    if not plans and not issues:
        issues.append(issue("layout.subjects", "no_subjects", "No subjects could be resolved."))
    return {"ok": not issues, "errors": issues, "subjects": plans, "layout": described["layout"]}


def _canonical_lookup(metadata: dict) -> dict[str, str]:
    """Map a source stem to a canonical name. A flat schema_mapping does not select files."""
    if not isinstance(metadata, dict):
        return {}
    mapping = metadata.get("schema_mapping")
    if not isinstance(mapping, dict):
        return {}
    source = mapping.get("signals") if isinstance(mapping.get("signals"), dict) else mapping
    found = {}
    reserved = {"files", "labels", "subject", "annotations", "signals"}
    for key, value in source.items():
        if key in reserved or not isinstance(key, str) or not isinstance(value, str):
            continue
        name = key.strip()
        canonical = value.strip()
        if not name or " " in name or not canonical or " " in canonical:
            continue
        found[name.lower()] = canonical
    return found


def _resolve_subject(subject: dict, definitions: list[dict], inventory: Inventory, canonical_names: dict | None = None) -> tuple[dict | None, list[dict]]:
    subject_id = subject["original_subject_id"]
    subject_path = subject["source_relative_path"]
    direct = [node for node in inventory.direct_children(subject_path) if not node.get("is_folder")]
    meta = next((node for node in direct if str(node.get("name") or "").lower() == "meta.json"), None)
    if not definitions:
        definitions = _files_as_signals(direct)
    issues: list[dict] = []
    signals = []
    for index, definition in enumerate(definitions):
        field = f"signals[{index}]"
        node, file_issue = _match_signal_file(direct, definition, field, subject_id)
        if file_issue:
            issues.append(file_issue)
            continue
        value_columns = definition.get("value_columns") or []
        if not value_columns and isinstance(definition.get("value_column"), str) and definition.get("value_column"):
            value_columns = [definition["value_column"]]
        if not value_columns:
            value_columns = ["value"]
        timestamp_column = definition.get("timestamp_column") or "time_sec"
        present = True
        rate = definition.get("sampling_frequency_hz")
        canonical = definition.get("canonical_name") or (canonical_names or {}).get(str(definition["name"]).lower(), "")
        signals.append(
            {
                "name": definition["name"],
                "required": True,
                "present": present,
                "path": node["relative_path"],
                "drive_id": node.get("drive_id"),
                "format": "csv",
                "timestamp_column": timestamp_column,
                "value_column": value_columns[0],
                "value_columns": value_columns,
                "sampling_frequency": rate if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate > 0 else None,
                "canonical_name": canonical if isinstance(canonical, str) else "",
            }
        )
    if issues:
        return None, issues
    return (
        {
            "original_subject_id": subject_id,
            "source_relative_path": subject_path,
            "drive_folder_id": subject.get("drive_folder_id") or "",
            "files": subject.get("files") or [],
            "metadata": {"path": meta["relative_path"] if meta is not None else ""},
            "signals": signals,
        },
        [],
    )


def _files_as_signals(direct: list[dict]) -> list[dict]:
    """Use the CSVs already in the subject folder when metadata does not name them."""
    definitions = []
    for node in direct:
        name = str(node.get("name") or "")
        if not name.lower().endswith(".csv"):
            continue
        definitions.append(
            {
                "name": Path(name).stem,
                "file_name": name,
                "canonical_name": "",
                "sampling_frequency_hz": None,
                "timestamp_column": "time_sec",
                "value_column": "value",
                "value_columns": [],
            }
        )
    definitions.sort(key=lambda item: item["name"].lower())
    return definitions


def _match_signal_file(direct: list[dict], definition: dict, field: str, subject_id: str):
    explicit = definition.get("file_name")
    if isinstance(explicit, str) and explicit.strip():
        matches = [node for node in direct if node["name"] == explicit]
        label = explicit
    else:
        stem = definition["name"].lower()
        matches = [
            node
            for node in direct
            if node["name"].lower().endswith(".csv") and Path(node["name"]).stem.lower() == stem
        ]
        label = f"{definition['name']}.csv"
    if len(matches) == 1:
        node = matches[0]
        if is_native(node):
            return None, issue(field, "google_native_file", f"'{node['relative_path']}' is a Google-native file.", node["relative_path"], subject_id)
        return node, None
    if not matches:
        return None, issue(field, "missing_signal", f"Subject is missing signal file '{label}'.", label, subject_id)
    return None, issue(field, "ambiguous_signal", f"More than one file matches signal '{definition['name']}'.", matches[0]["relative_path"], subject_id)


def _public_node(node: dict) -> dict:
    return {
        "name": node.get("name") or "",
        "drive_id": node.get("drive_id") or "",
        "relative_path": node.get("relative_path") or "",
        "mime_type": node.get("mime_type") or "",
        "size": node.get("size"),
        "modified": node.get("modified") or "",
        "checksum": node.get("checksum") or "",
    }


def _named_columns(value) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip() and " " not in item and "\t" not in item]


def affects_subject(subject_path: str, metadata_path: str, signal_paths: set[str], file_path: str) -> bool:
    if metadata_path and file_path == metadata_path:
        return True
    if file_path in signal_paths:
        return True
    return bool(subject_path) and file_path.startswith(subject_path + "/")
