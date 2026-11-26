"""Subject-wise synchronization from a Drive inventory to raw and normalized storage."""

from __future__ import annotations

from pathlib import Path

from dataset_service.db_utils.database import db
from dataset_service.model.dataset import (
    Dataset,
    DatasetFile,
    DatasetSubject,
    DatasetSynchronization,
    ManifestSnapshot,
    NormalizedSignal,
    ProcessingCheckpoint,
    utcnow,
)
from dataset_service.service.errors import DatasetError
from dataset_service.service.hashing import stable_hash
from dataset_service.service.manifest_schema import metadata_effect
from dataset_service.service.ingestion import notify_platform, read_normalized_subject
from dataset_service.service.normalize import normalize_subject, write_dataset_record
from dataset_service.service.resolver import Inventory, affects_subject, discover_subjects, is_native, validate_tree
from dataset_service.service.local_layout import claim_subject_dir, retire_subject_copies
from dataset_service.service.storage import raw_file, retire_normalized


class Synchronizer:
    def execute(self, dataset_id: int, token: str, sync_id: int) -> dict:
        try:
            self._run(dataset_id, token, sync_id)
        except Exception as exc:
            db.session.rollback()
            self._fail_run(dataset_id, sync_id, exc)
        return summary(sync_id)

    def _run(self, dataset_id: int, token: str, sync_id: int) -> None:
        dataset = _dataset(dataset_id)
        sync = _sync(sync_id)
        manifest = _manifest(dataset)
        document = manifest.document_json
        from dataset_service.service.drive_client import open_drive

        client = open_drive(token)
        try:
            nodes = client.inventory(dataset.drive_root_folder_id)
            inventory = Inventory(nodes)
            if inventory.duplicate_paths:
                raise DatasetError("Drive inventory contains ambiguous paths.")
            self._checkpoint(dataset.id, "dataset", "inventory", "complete", stable_hash(sorted(node["drive_id"] for node in nodes)))
            self._upsert_nodes(dataset, nodes)
            db.session.commit()
            discovered, discovery_issues = discover_subjects(inventory)
            if discovery_issues:
                raise DatasetError(discovery_issues[0]["message"])
            self._note_metadata_drift(dataset.id, document, inventory)
            report = validate_tree(document, nodes)
            plans = {item["original_subject_id"]: item for item in report["subjects"]}
            problems = _problems(report["errors"])
            subjects = self._reconcile_subjects(dataset, discovered, document)
            db.session.commit()
            self._checkpoint(
                dataset.id,
                "dataset",
                "subject_discovery",
                "complete",
                stable_hash(sorted(item["original_subject_id"] for item in discovered)),
            )
            for subject in subjects:
                if subject.status in {"pending", "failed"}:
                    subject.status = "downloading"
                    subject.updated_at = utcnow()
            db.session.commit()
            downloaded, failed_files = self._download(dataset.id, client, nodes)
            db.session.commit()
            structure_hash = stable_hash(metadata_effect(document))
            failed_subjects = 0
            for subject in subjects:
                if subject.status == "removed":
                    continue
                plan = plans.get(subject.original_subject_id)
                if plan is not None:
                    plan = _with_label_rules(plan, document.get("metadata"))
                if plan is None:
                    message = "; ".join(problems.get(subject.original_subject_id) or ["Subject files do not match the manifest."])
                    self._fail(dataset.id, subject.id, "signals_resolved", message, "")
                    failed_subjects += 1
                    continue
                outcome = self._process_subject(dataset.id, subject.id, plan, structure_hash)
                if outcome == "failed":
                    failed_subjects += 1
            active = [row for row in _subjects(dataset.id) if row.status != "removed"]
            ingested = [row.canonical_subject_id for row in active if row.status == "ingested"]
            try:
                notify_platform(dataset.id, Path(dataset.normalized_storage_path), ingested)
            except DatasetError as exc:
                sync = _sync(sync_id)
                sync.error_summary = exc.message
            write_dataset_record(dataset.id, document)
            file_count = sum(1 for node in nodes if not node.get("is_folder"))
            self._finish(dataset.id, sync_id, file_count, downloaded, failed_files, len(active), len(ingested), failed_subjects)
        finally:
            client.close()

    def _upsert_nodes(self, dataset: Dataset, nodes: list[dict]) -> None:
        existing = {
            row.drive_file_id: row
            for row in db.session.query(DatasetFile).filter_by(dataset_id=dataset.id).all()
        }
        seen = set()
        for node in nodes:
            drive_id = node.get("drive_id")
            if not drive_id:
                continue
            seen.add(drive_id)
            row = existing.get(drive_id)
            if row is None:
                row = DatasetFile(dataset_id=dataset.id, drive_file_id=drive_id)
                db.session.add(row)
                existing[drive_id] = row
            row.parent_drive_id = node.get("parent_id")
            row.relative_path = node["relative_path"]
            row.filename = node["name"]
            row.mime_type = node.get("mime_type") or ""
            row.size_bytes = node.get("size")
            row.remote_modified = node.get("modified")
            row.is_folder = bool(node.get("is_folder"))
            row.deleted = False
            if row.is_folder:
                row.download_status = "verified"
                row.local_path = ""
        for drive_id, row in existing.items():
            if drive_id in seen or row.deleted:
                continue
            row.deleted = True
            row.download_status = "deleted"
            if row.local_path and Path(row.local_path).is_file():
                Path(row.local_path).unlink()
        db.session.flush()

    def _download(self, dataset_id: int, client, nodes: list[dict]) -> tuple[int, int]:
        downloaded = 0
        failed = 0
        for node in nodes:
            if node.get("is_folder") or not node.get("drive_id"):
                continue
            row = (
                db.session.query(DatasetFile)
                .filter_by(dataset_id=dataset_id, drive_file_id=node["drive_id"])
                .one()
            )
            if is_native(node):
                row.download_status = "unsupported"
                db.session.commit()
                continue
            if _same_remote(row, node):
                dest = raw_file(dataset_id, node["relative_path"])
                current = Path(row.local_path)
                if current.resolve() != dest.resolve():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    current.replace(dest)
                    row.local_path = str(dest)
                    db.session.commit()
                downloaded += 1
                continue
            try:
                dest = raw_file(dataset_id, node["relative_path"])
                stats = client.download(node["drive_id"], dest, node.get("checksum"))
            except Exception:
                row.download_status = "failed"
                failed += 1
                db.session.commit()
                continue
            row.local_path = str(dest)
            row.size_bytes = stats["size"]
            row.checksum = node.get("checksum") or stats["md5"]
            row.sha256 = stats["sha256"]
            row.remote_modified = node.get("modified")
            row.download_status = "verified"
            row.last_verified_at = utcnow()
            row.deleted = False
            downloaded += 1
            db.session.commit()
        return downloaded, failed

    def _note_metadata_drift(self, dataset_id: int, document: dict, inventory: Inventory) -> None:
        recorded = ((document.get("source") or {}).get("metadata_file") or {}) if isinstance(document, dict) else {}
        relative = str(recorded.get("relative_path") or "")
        remote = inventory.files.get(relative) if relative else None
        changed = False
        if remote is not None and recorded.get("checksum") and remote.get("checksum"):
            changed = remote.get("checksum") != recorded.get("checksum")
        self._checkpoint(
            dataset_id,
            "dataset",
            "metadata_document",
            "changed" if changed else "complete",
            stable_hash(recorded),
            "The metadata document changed after registration. The registered metadata is still used." if changed else "",
        )

    def _reconcile_subjects(self, dataset: Dataset, discovered: list[dict], document: dict) -> list[DatasetSubject]:
        current = {row.original_subject_id: row for row in _subjects(dataset.id)}
        found = {item["original_subject_id"]: item for item in discovered}
        mapping = {row.original_subject_id: row.canonical_subject_id for row in current.values()}
        for item in (document or {}).get("subjects") or []:
            if isinstance(item, dict) and item.get("source_id") and item.get("canonical_id"):
                mapping.setdefault(str(item["source_id"]), str(item["canonical_id"]))
        assigned = _assign_canonical(mapping, [item["original_subject_id"] for item in discovered if item["original_subject_id"] not in mapping])
        for original, item in found.items():
            row = current.get(original)
            if row is None:
                row = DatasetSubject(
                    dataset_id=dataset.id,
                    original_subject_id=original,
                    canonical_subject_id=assigned[original],
                    source_relative_path=item["source_relative_path"],
                    status="pending",
                )
                db.session.add(row)
                current[original] = row
            else:
                row.source_relative_path = item["source_relative_path"]
                if row.status == "removed":
                    row.status = "pending"
                    row.error_message = ""
                    row.error_stage = None
        for original, row in current.items():
            if original not in found and row.status != "removed":
                row.status = "removed"
                retire_subject_copies(Path(dataset.normalized_storage_path), original)
                retire_normalized(dataset.id, row.canonical_subject_id)
        db.session.flush()
        return list(current.values())

    def _process_subject(self, dataset_id: int, subject_id: int, plan: dict, structure_hash: str) -> str:
        subject = db.session.get(DatasetSubject, subject_id)
        relevant = _relevant_files(dataset_id, subject.source_relative_path, plan)
        fingerprint = stable_hash(
            {
                "structure": structure_hash,
                "files": [
                    {
                        "id": row.drive_file_id,
                        "path": row.relative_path,
                        "checksum": row.checksum,
                        "modified": row.remote_modified,
                        "size": row.size_bytes,
                        "status": row.download_status,
                    }
                    for row in sorted(relevant, key=lambda item: item.drive_file_id)
                ],
            }
        )
        scope = subject.canonical_subject_id
        if (
            subject.status == "ingested"
            and subject.normalization_hash == fingerprint
            and self._done(dataset_id, scope, "ingestion", fingerprint)
        ):
            subject.last_sync_at = utcnow()
            db.session.commit()
            return "skipped"
        if not _required_ready(plan, {row.relative_path: row for row in relevant}):
            self._fail(dataset_id, subject.id, "download", "A required file was not downloaded.", fingerprint)
            return "failed"
        subject.status = "downloaded"
        subject.updated_at = utcnow()
        db.session.commit()
        for stage in ("download", "download_verified", "metadata_resolved", "signals_resolved"):
            self._checkpoint(dataset_id, scope, stage, "complete", fingerprint)
        folder_ready = self._done(dataset_id, scope, "normalized_validated", fingerprint) and subject.normalization_hash == fingerprint
        dataset = _dataset(dataset_id)
        local_root = Path(dataset.normalized_storage_path)
        destination = claim_subject_dir(local_root, subject.original_subject_id, plan.get("metadata"))
        if not folder_ready:
            subject.status = "normalizing"
            db.session.commit()
            try:
                retire_subject_copies(local_root, subject.original_subject_id, keep=destination)
                normalize_subject(
                    dataset_id,
                    subject.canonical_subject_id,
                    subject.original_subject_id,
                    plan,
                    destination,
                )
            except Exception as exc:
                self._fail(dataset_id, subject.id, "normalization", str(exc), fingerprint)
                return "failed"
            subject = db.session.get(DatasetSubject, subject_id)
            subject.status = "normalized"
            subject.normalization_hash = fingerprint
            subject.error_message = ""
            subject.error_stage = None
            self._checkpoint(dataset_id, scope, "normalization", "complete", fingerprint)
            self._checkpoint(dataset_id, scope, "normalized_validated", "complete", fingerprint)
            db.session.commit()
        subject = db.session.get(DatasetSubject, subject_id)
        subject.status = "ingesting"
        db.session.commit()
        try:
            rows = read_normalized_subject(destination, subject.canonical_subject_id)
            self._replace_signals(dataset_id, subject.id, rows)
        except Exception as exc:
            self._fail(dataset_id, subject.id, "ingestion", str(exc), fingerprint)
            return "failed"
        subject = db.session.get(DatasetSubject, subject_id)
        subject.status = "ingested"
        subject.ingestion_status = "complete"
        subject.error_stage = None
        subject.error_message = ""
        subject.last_sync_at = utcnow()
        subject.updated_at = utcnow()
        self._checkpoint(dataset_id, scope, "ingestion", "complete", fingerprint)
        self._link_files(dataset_id, subject, plan)
        db.session.commit()
        return "ingested"

    def _replace_signals(self, dataset_id: int, subject_id: int, rows: list[dict]) -> None:
        db.session.query(NormalizedSignal).filter_by(dataset_id=dataset_id, subject_id=subject_id).delete()
        for row in rows:
            db.session.add(
                NormalizedSignal(
                    dataset_id=dataset_id,
                    subject_id=subject_id,
                    signal_name=row["signal_name"],
                    file_name=row["file_name"],
                    file_path=row["file_path"],
                    sampling_frequency=row["sampling_frequency"],
                    timestamp_column=row["timestamp_column"] or "timestamp",
                    value_column=row["value_column"] or "value",
                    checksum=row["checksum"],
                    n_rows=row["n_rows"],
                    file_size=row["file_size"],
                )
            )

    def _link_files(self, dataset_id: int, subject: DatasetSubject, plan: dict) -> None:
        signal_paths = {item["path"] for item in plan["signals"] if item.get("present")}
        metadata_path = plan["metadata"]["path"]
        for row in db.session.query(DatasetFile).filter_by(dataset_id=dataset_id, deleted=False, is_folder=False).all():
            if affects_subject(subject.source_relative_path, metadata_path, signal_paths, row.relative_path):
                row.subject_id = subject.id

    def _fail(self, dataset_id: int, subject_id: int, stage: str, message: str, fingerprint: str) -> None:
        db.session.rollback()
        subject = db.session.get(DatasetSubject, subject_id)
        subject.status = "failed"
        subject.error_stage = stage
        subject.error_message = message[:2000]
        subject.updated_at = utcnow()
        if stage == "ingestion":
            subject.ingestion_status = "failed"
        self._checkpoint(dataset_id, subject.canonical_subject_id, stage, "failed", fingerprint, message[:2000])
        db.session.commit()

    def _finish(self, dataset_id, sync_id, total_nodes, downloaded, failed_files, total_subjects, ingested, failed_subjects) -> None:
        dataset = _dataset(dataset_id)
        sync = _sync(sync_id)
        dataset.status = _status(total_subjects, ingested, failed_subjects, sync.prior_status)
        dataset.last_sync_at = utcnow()
        dataset.updated_at = utcnow()
        sync.total_files = total_nodes
        sync.downloaded_files = downloaded
        sync.failed_files = failed_files
        sync.total_subjects = total_subjects
        sync.processed_subjects = ingested
        sync.failed_subjects = failed_subjects
        sync.completed_at = utcnow()
        sync.status = "partial" if failed_subjects or failed_files or sync.error_summary else "completed"
        finished = sync.status
        owner = dataset.owner_user_id
        db.session.commit()
        from dataset_service.service.platform import record_audit

        record_audit(
            owner,
            "DATASET_SYNCED",
            "dataset",
            dataset_id,
            {"status": finished, "processed_subjects": ingested, "failed_subjects": failed_subjects},
        )

    def _fail_run(self, dataset_id: int, sync_id: int, exc: Exception) -> None:
        dataset = _dataset(dataset_id)
        sync = _sync(sync_id)
        subjects = _subjects(dataset_id)
        active = [row for row in subjects if row.status != "removed"]
        ingested = sum(1 for row in active if row.status == "ingested")
        failed = sum(1 for row in active if row.status == "failed")
        dataset.status = _status(len(active), ingested, failed, sync.prior_status)
        dataset.updated_at = utcnow()
        sync.status = "failed"
        sync.error_summary = str(exc)[:2000]
        sync.completed_at = utcnow()
        owner = dataset.owner_user_id
        message = sync.error_summary
        db.session.commit()
        from dataset_service.service.platform import record_audit

        record_audit(owner, "DATASET_SYNC_FAILED", "dataset", dataset_id, {"error": message})

    def _checkpoint(self, dataset_id: int, scope: str, stage: str, status: str, fingerprint: str, message: str = "") -> None:
        row = (
            db.session.query(ProcessingCheckpoint)
            .filter_by(dataset_id=dataset_id, scope_key=scope, stage=stage)
            .one_or_none()
        )
        if row is None:
            row = ProcessingCheckpoint(
                dataset_id=dataset_id,
                scope_key=scope,
                stage=stage,
                status=status,
                fingerprint=fingerprint,
                message=message,
            )
            db.session.add(row)
        else:
            row.status = status
            row.fingerprint = fingerprint
            row.message = message
            row.updated_at = utcnow()

    def _done(self, dataset_id: int, scope: str, stage: str, fingerprint: str) -> bool:
        row = (
            db.session.query(ProcessingCheckpoint)
            .filter_by(dataset_id=dataset_id, scope_key=scope, stage=stage)
            .one_or_none()
        )
        return row is not None and row.status == "complete" and row.fingerprint == fingerprint


def _with_label_rules(plan: dict, metadata) -> dict:
    """Copy the schema mapping onto the subject plan."""
    prepared = dict(plan)
    carried = dict(prepared.get("metadata") or {})
    if isinstance(metadata, dict):
        for key in ("schema_mapping",):
            if key in metadata:
                carried[key] = metadata[key]
    prepared["metadata"] = carried
    return prepared


def summary(sync_id: int) -> dict:
    sync = _sync(sync_id)
    return {
        "synchronization_id": sync.id,
        "dataset_id": sync.dataset_id,
        "sync_type": sync.sync_type,
        "status": sync.status,
        "total_files": sync.total_files,
        "downloaded_files": sync.downloaded_files,
        "failed_files": sync.failed_files,
        "total_subjects": sync.total_subjects,
        "processed_subjects": sync.processed_subjects,
        "failed_subjects": sync.failed_subjects,
        "error_summary": sync.error_summary,
        "normalized_storage_path": _dataset(sync.dataset_id).normalized_storage_path,
    }


def _same_remote(row: DatasetFile, node: dict) -> bool:
    if row.deleted or row.download_status != "verified" or not row.local_path or not Path(row.local_path).is_file():
        return False
    remote_md5 = node.get("checksum")
    if remote_md5:
        return row.checksum == remote_md5
    size_ok = node.get("size") is None or row.size_bytes == int(node["size"])
    modified_ok = not node.get("modified") or row.remote_modified == node.get("modified")
    return size_ok and modified_ok


def _required_ready(plan: dict, by_path: dict) -> bool:
    metadata_path = str((plan.get("metadata") or {}).get("path") or "")
    if metadata_path:
        metadata = by_path.get(metadata_path)
        if metadata is None or metadata.deleted or metadata.download_status != "verified":
            return False
    for signal in plan["signals"]:
        if not signal.get("required", True):
            continue
        row = by_path.get(signal["path"])
        if row is None or row.deleted or row.download_status != "verified":
            return False
    return True


def _relevant_files(dataset_id: int, subject_path: str, plan: dict) -> list[DatasetFile]:
    signal_paths = {item["path"] for item in plan["signals"]}
    metadata_path = plan["metadata"]["path"]
    rows = db.session.query(DatasetFile).filter_by(dataset_id=dataset_id, is_folder=False).all()
    return [
        row
        for row in rows
        if not row.deleted and affects_subject(subject_path, metadata_path, signal_paths, row.relative_path)
    ]


def _assign_canonical(existing: dict[str, str], originals: list[str]) -> dict[str, str]:
    used = set(existing.values())
    number = 1
    for value in used:
        if value.startswith("S") and value[1:].isdigit():
            number = max(number, int(value[1:]) + 1)
    mapping = dict(existing)
    for original in sorted(originals):
        while True:
            code = f"S{number:02d}"
            number += 1
            if code not in used:
                break
        used.add(code)
        mapping[original] = code
    return mapping


def _problems(errors: list[dict]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for item in errors:
        subject_id = item.get("subject_id")
        if subject_id:
            grouped.setdefault(subject_id, []).append(item["message"])
    return grouped


def _status(total: int, ingested: int, failed: int, prior: str) -> str:
    if total == 0:
        return prior if prior != "syncing" else "registered"
    if failed and ingested:
        return "partial"
    if failed:
        return "failed"
    if ingested == total:
        return "ready"
    return "partial"


def _dataset(dataset_id: int) -> Dataset:
    row = db.session.get(Dataset, dataset_id)
    if row is None:
        raise DatasetError("Dataset not found.", 404)
    return row


def _sync(sync_id: int) -> DatasetSynchronization:
    row = db.session.get(DatasetSynchronization, sync_id)
    if row is None:
        raise DatasetError("Synchronization not found.", 404)
    return row


def _manifest(dataset: Dataset) -> ManifestSnapshot:
    row = db.session.get(ManifestSnapshot, dataset.active_manifest_id)
    if row is None:
        raise DatasetError("Dataset has no active manifest.", 409)
    return row


def _subjects(dataset_id: int) -> list[DatasetSubject]:
    return (
        db.session.query(DatasetSubject)
        .filter_by(dataset_id=dataset_id)
        .order_by(DatasetSubject.canonical_subject_id.asc())
        .all()
    )
