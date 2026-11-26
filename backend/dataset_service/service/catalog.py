"""Register a dataset record, then download the Drive folder unchanged during synchronization."""

from __future__ import annotations

import json
import threading

from flask import current_app

from dataset_service.db_utils.database import db
from dataset_service.model.dataset import Dataset, DatasetSynchronization, ManifestSnapshot, utcnow
from dataset_service.service.errors import DatasetError
from dataset_service.service.hashing import stable_hash
from dataset_service.service.manifest_schema import (
    MANIFEST_VERSION,
    build_manifest,
    issue,
    parse_experimental,
)
from dataset_service.service.local_layout import local_dataset_dir
from dataset_service.service.storage import dataset_dir, raw_dir
from dataset_service.service.sync import Synchronizer, summary


class DatasetCatalog:
    def get(self, dataset_id: int, owner: str | None) -> Dataset:
        dataset = db.session.get(Dataset, dataset_id)
        if dataset is None:
            raise DatasetError("Dataset not found.", 404)
        if owner and dataset.owner_user_id and str(dataset.owner_user_id) != str(owner):
            raise DatasetError("Dataset not found.", 404)
        return dataset

    def list_datasets(self, owner: str | None) -> list[Dataset]:
        query = db.session.query(Dataset).order_by(Dataset.id.asc())
        if owner:
            query = query.filter(Dataset.owner_user_id == owner)
        return query.all()

    def browse_folders(self, payload: dict, token_provider) -> dict:
        folder_id = str(payload.get("folder_id") or "root").strip() or "root"
        client = self._drive(token_provider)
        try:
            rows = []
            for item in client.list_children(folder_id):
                if item.get("mimeType") != "application/vnd.google-apps.folder":
                    continue
                if not item.get("id") or not item.get("name"):
                    continue
                rows.append({"id": item["id"], "name": item["name"]})
            rows.sort(key=lambda row: row["name"].lower())
            return {"folder_id": folder_id, "folders": rows}
        finally:
            client.close()

    def _drive(self, token_provider):
        token = token_provider()
        if not token:
            raise DatasetError("Google Drive is not connected", 409)
        from dataset_service.service.drive_client import open_drive

        return open_drive(token)

    def register(self, payload: dict, owner: str | None) -> Dataset:
        owner = str(owner or "").strip()
        if not owner:
            raise DatasetError("Sign in before registering a dataset.", 401)
        name = str(payload.get("name") or "").strip()
        if not name:
            raise DatasetError("Dataset name is required.")
        metadata, issues = self._metadata(payload)
        if issues:
            raise DatasetError("Dataset metadata is not valid.", 400, issues)
        document = build_manifest(payload, metadata, {"subjects": [], "layout": {}})
        folder_id = str(payload.get("drive_folder_id") or "").strip()
        if not folder_id:
            raise DatasetError("A Google Drive folder id is required.")
        existing = (
            db.session.query(Dataset)
            .filter_by(drive_root_folder_id=folder_id, owner_user_id=owner)
            .one_or_none()
        )
        if existing:
            raise DatasetError("This Drive folder is already registered.", 409)
        description = str(document["dataset"].get("description") or "")
        version = str(document["dataset"].get("version") or "").strip()
        if not version:
            raise DatasetError("Dataset version is required.")
        if len(version) > 40:
            raise DatasetError("Dataset version must be 40 characters or fewer.")
        dataset = Dataset(
            name=name,
            description=description,
            version=version,
            owner_user_id=owner,
            drive_root_folder_id=folder_id,
            status="registered",
        )
        db.session.add(dataset)
        db.session.flush()
        dataset.raw_storage_path = str(raw_dir(dataset.id))
        dataset.normalized_storage_path = str(local_dataset_dir(name, dataset.id))
        snapshot = self._snapshot(dataset, document, owner, {"subjects": []}, None)
        dataset.active_manifest_id = snapshot.id
        self._write_manifest_copy(dataset.id, document)
        db.session.commit()
        db.session.refresh(dataset)
        from dataset_service.service.platform import record_audit

        record_audit(owner, "DATASET_REGISTERED", "dataset", dataset.id, {"name": dataset.name, "version": dataset.version})
        return dataset

    def manifest(self, dataset_id: int, owner: str | None) -> ManifestSnapshot:
        dataset = self.get(dataset_id, owner)
        snapshot = db.session.get(ManifestSnapshot, dataset.active_manifest_id)
        if snapshot is None:
            raise DatasetError("Dataset has no active manifest.", 404)
        return snapshot

    def replace_manifest(self, dataset_id: int, payload: dict, owner: str | None, token_provider, wait: bool = False) -> dict:
        dataset = self.get(dataset_id, owner)
        if dataset.status == "syncing":
            raise DatasetError("Wait for the current synchronization to finish.", 409)
        current = self.manifest(dataset_id, owner)
        metadata, issues = self._metadata(
            {
                **payload,
                "name": payload.get("name") or dataset.name,
                "version": payload.get("version") or dataset.version,
                "description": payload.get("description") or dataset.description,
            }
        )
        if issues:
            raise DatasetError("Manifest validation failed. The active manifest was not changed.", 400, issues)
        document = build_manifest(
            {
                **payload,
                "drive_folder_id": dataset.drive_root_folder_id,
                "name": payload.get("name") or dataset.name,
                "version": payload.get("version") or dataset.version,
                "description": payload.get("description") or dataset.description,
            },
            metadata,
            {"subjects": [], "layout": {}},
            existing_subjects=list((current.document_json or {}).get("subjects") or []),
        )
        next_version = str((document.get("dataset") or {}).get("version") or "").strip()
        if next_version:
            if len(next_version) > 40:
                raise DatasetError("Dataset version must be 40 characters or fewer.")
            dataset.version = next_version
        snapshot = self._snapshot(dataset, document, owner, {"subjects": []}, None)
        dataset.active_manifest_id = snapshot.id
        dataset.updated_at = utcnow()
        self._write_manifest_copy(dataset.id, document)
        db.session.commit()
        return {"snapshot": snapshot, "reprocess_required": False, "sync": None}

    def start_sync(self, dataset_id: int, owner: str | None, token_provider, wait: bool = False, sync_type: str | None = None) -> dict:
        dataset = self.get(dataset_id, owner)
        if dataset.status == "syncing":
            raise DatasetError("A synchronization is already running.", 409)
        token = token_provider()
        if not token:
            raise DatasetError("Google Drive is not connected", 409)
        prior = dataset.status
        finished = (
            db.session.query(DatasetSynchronization)
            .filter_by(dataset_id=dataset.id)
            .filter(DatasetSynchronization.status.in_(("completed", "partial", "failed")))
            .count()
        )
        kind = sync_type or ("initial" if finished == 0 else "incremental")
        row = DatasetSynchronization(
            dataset_id=dataset.id,
            sync_type=kind,
            status="running",
            manifest_snapshot_id=dataset.active_manifest_id,
            prior_status=prior,
        )
        dataset.status = "syncing"
        dataset.updated_at = utcnow()
        db.session.add(row)
        db.session.commit()
        if wait:
            return Synchronizer().execute(dataset.id, token, row.id)
        app = current_app._get_current_object()
        thread = threading.Thread(
            target=_background_sync,
            args=(app, dataset.id, token, row.id),
            daemon=True,
        )
        thread.start()
        return summary(row.id)

    def retry_subject(self, dataset_id: int, subject_id: int, owner: str | None, token_provider, wait: bool = False) -> dict:
        from dataset_service.model.dataset import DatasetSubject

        dataset = self.get(dataset_id, owner)
        subject = db.session.get(DatasetSubject, subject_id)
        if subject is None or subject.dataset_id != dataset.id:
            raise DatasetError("Subject not found.", 404)
        if subject.status != "failed":
            raise DatasetError("Only a failed subject can be retried.", 409)
        return self.start_sync(dataset.id, owner, token_provider, wait=wait, sync_type="retry")

    def _metadata(self, payload: dict) -> tuple[dict | None, list[dict]]:
        document, issues = parse_experimental(payload)
        if document is None:
            return None, issues
        version = str(payload.get("version") or "").strip()
        if version and len(version) > 40:
            issues.append(issue("version", "too_long", "Dataset version must be 40 characters or fewer."))
        return document, issues

    def _snapshot(self, dataset: Dataset, document: dict, owner: str | None, report: dict, sync_id: int | None) -> ManifestSnapshot:
        preview = [
            {
                "original_subject_id": item["original_subject_id"],
                "source_relative_path": item["source_relative_path"],
                "signals": [signal["name"] for signal in item["signals"] if signal.get("present")],
            }
            for item in report.get("subjects") or []
        ]
        snapshot = ManifestSnapshot(
            dataset_id=dataset.id,
            document_json=document,
            spec_version=str(document.get("manifest_version") or MANIFEST_VERSION),
            content_hash=stable_hash(document),
            uploaded_by=owner,
            validation_status="valid",
            validation_result={"subject_count": len(preview), "subjects": preview},
            synchronization_id=sync_id,
        )
        db.session.add(snapshot)
        db.session.flush()
        return snapshot

    def _write_manifest_copy(self, dataset_id: int, document: dict) -> None:
        path = dataset_dir(dataset_id) / "manifest.json"
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def _background_sync(app, dataset_id: int, token: str, sync_id: int) -> None:
    with app.app_context():
        try:
            Synchronizer().execute(dataset_id, token, sync_id)
        finally:
            db.session.remove()
