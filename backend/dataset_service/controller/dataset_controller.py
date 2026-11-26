import os

import httpx
from flask import jsonify, request

from dataset_service.service.catalog import DatasetCatalog
from dataset_service.service.errors import DatasetError
from dataset_service.service.manifest_schema import SCHEMA
from dataset_service.view.dataset_view import DatasetView


def _owner() -> str:
    header = (request.headers.get("X-User-Id") or "").strip()
    if header:
        return header
    authorization = request.headers.get("Authorization", "").strip()
    if not authorization:
        raise DatasetError("Authentication required", 401)
    base = os.getenv("IDENTITY_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    try:
        response = httpx.get(
            f"{base}/api/auth/verify",
            headers={"Authorization": authorization},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise DatasetError("Authentication required", 401) from exc
    if response.status_code != 200:
        raise DatasetError("Authentication required", 401)
    user_id = (response.headers.get("X-User-Id") or "").strip()
    if not user_id:
        body = response.json() if response.content else {}
        user_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
    if not user_id:
        raise DatasetError("Authentication required", 401)
    return user_id


def _json() -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise DatasetError("Request body must be a JSON object.")
    return payload


def drive_token_provider():
    """Return a callable that can mint a Drive token outside the request thread."""
    explicit = (request.headers.get("X-Drive-Access-Token") or "").strip()
    authorization = request.headers.get("Authorization", "").strip()

    def provide() -> str | None:
        if explicit:
            return explicit
        if not authorization:
            return None
        base = os.getenv("IDENTITY_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
        try:
            response = httpx.get(
                f"{base}/api/auth/drive-token",
                headers={"Authorization": authorization},
                timeout=15,
            )
        except httpx.HTTPError as exc:
            raise DatasetError("Google Drive access could not be refreshed", 502) from exc
        if response.status_code == 409:
            raise DatasetError("Google Drive is not connected", 409)
        if response.status_code == 401:
            detail = "Google Drive access has expired. Sign in again."
            body = response.json() if response.content else {}
            if isinstance(body, dict) and body.get("detail"):
                detail = str(body["detail"])
            raise DatasetError(detail, 401)
        if response.status_code != 200:
            raise DatasetError("Google Drive access could not be refreshed", 502)
        body = response.json()
        token = body.get("access_token") if isinstance(body, dict) else None
        if not token:
            raise DatasetError("Google Drive access could not be refreshed", 502)
        return token

    return provide


class DatasetController:
    def __init__(self):
        self.service = DatasetCatalog()

    def health(self):
        return jsonify({"status": "ok", "name": "dataset"})

    def schema(self):
        return jsonify(SCHEMA)

    def browse(self):
        return jsonify(self.service.browse_folders(_json(), drive_token_provider()))

    def register(self):
        dataset = self.service.register(_json(), _owner())
        return jsonify(DatasetView.dataset(dataset)), 201

    def list_datasets(self):
        rows = self.service.list_datasets(_owner())
        return jsonify([DatasetView.dataset(row) for row in rows])

    def get_dataset(self, dataset_id: int):
        return jsonify(DatasetView.dataset(self.service.get(dataset_id, _owner())))

    def manifest(self, dataset_id: int):
        return jsonify(DatasetView.manifest(self.service.manifest(dataset_id, _owner())))

    def replace_manifest(self, dataset_id: int):
        payload = _json()
        wait = bool(payload.get("wait"))
        result = self.service.replace_manifest(dataset_id, payload, _owner(), drive_token_provider(), wait=wait)
        body = DatasetView.manifest(result["snapshot"])
        body["reprocess_required"] = result["reprocess_required"]
        body["sync"] = result["sync"]
        return jsonify(body)

    def sync(self, dataset_id: int):
        payload = _json()
        result = self.service.start_sync(dataset_id, _owner(), drive_token_provider(), wait=bool(payload.get("wait")))
        status = 200 if payload.get("wait") else 202
        return jsonify(result), status

    def subjects(self, dataset_id: int):
        from dataset_service.db_utils.database import db
        from dataset_service.model.dataset import DatasetSubject

        dataset = self.service.get(dataset_id, _owner())
        rows = (
            db.session.query(DatasetSubject)
            .filter_by(dataset_id=dataset.id)
            .order_by(DatasetSubject.canonical_subject_id.asc())
            .all()
        )
        from dataset_service.service.signals import canonical_aliases

        return jsonify([DatasetView.subject(row, canonical_aliases(dataset)) for row in rows])

    def signals(self, dataset_id: int):
        from dataset_service.service.signals import load_signal_series

        dataset = self.service.get(dataset_id, _owner())
        subject_raw = (request.args.get("subject_id") or "").strip()
        signal = (request.args.get("signal") or request.args.get("canonical") or "").strip()
        if not subject_raw or not signal:
            raise DatasetError("subject_id and signal are required.")
        try:
            subject_id = int(subject_raw)
        except ValueError as exc:
            raise DatasetError("subject_id and signal are required.") from exc
        max_raw = (request.args.get("max_points") or "").strip()
        max_points = 2500
        if max_raw:
            try:
                max_points = int(max_raw)
            except ValueError as exc:
                raise DatasetError("max_points must be a whole number.") from exc
        if max_points < 50 or max_points > 8000:
            raise DatasetError("max_points must be between 50 and 8000.")
        return jsonify(load_signal_series(dataset, subject_id, signal, max_points))

    def files(self, dataset_id: int):
        from dataset_service.db_utils.database import db
        from dataset_service.model.dataset import DatasetFile

        dataset = self.service.get(dataset_id, _owner())
        rows = (
            db.session.query(DatasetFile)
            .filter_by(dataset_id=dataset.id)
            .order_by(DatasetFile.relative_path.asc())
            .all()
        )
        return jsonify([DatasetView.remote_file(row) for row in rows])

    def syncs(self, dataset_id: int):
        from dataset_service.db_utils.database import db
        from dataset_service.model.dataset import DatasetSynchronization

        dataset = self.service.get(dataset_id, _owner())
        rows = (
            db.session.query(DatasetSynchronization)
            .filter_by(dataset_id=dataset.id)
            .order_by(DatasetSynchronization.id.desc())
            .all()
        )
        return jsonify([DatasetView.sync(row) for row in rows])

    def quality(self, dataset_id: int):
        from dataset_service.service.quality import assess_quality

        return jsonify(DatasetView.quality(assess_quality(_owner(), dataset_id)))

    def latest_quality(self, dataset_id: int):
        from dataset_service.service.quality import latest_quality

        return jsonify(DatasetView.quality(latest_quality(_owner(), dataset_id)))

    def verify(self, dataset_id: int):
        from dataset_service.service.quality import verify_integrity

        return jsonify(verify_integrity(_owner(), dataset_id))

    def dashboard(self):
        from dataset_service.service.platform import dashboard

        return jsonify(dashboard(_owner()))

    def audits(self):
        from dataset_service.service.platform import audit_dict, list_audits

        return jsonify([audit_dict(row) for row in list_audits(_owner())])

    def record_audit(self):
        from dataset_service.service.platform import audit_dict, record_audit

        payload = _json()
        row = record_audit(
            _owner(),
            payload.get("action"),
            payload.get("entity_type"),
            payload.get("entity_id"),
            payload.get("metadata") if "metadata" in payload else {},
        )
        return jsonify(audit_dict(row)), 201

    def record_lineage(self):
        from dataset_service.service.platform import record_edge

        edge, created = record_edge(_owner(), _json())
        body = {
            "id": edge.id,
            "created": created,
            "parent_type": edge.parent_type,
            "parent_id": edge.parent_id,
            "child_type": edge.child_type,
            "child_id": edge.child_id,
            "relation": edge.relation,
        }
        return jsonify(body), 201 if created else 200

    def lineage(self):
        from dataset_service.service.platform import lineage_graph

        return jsonify(lineage_graph(_owner(), request.args.get("entity_type"), request.args.get("entity_id")))

    def affected(self):
        from dataset_service.service.platform import affected

        return jsonify(affected(_owner(), request.args.get("entity_type"), request.args.get("entity_id")))

    def retry(self, dataset_id: int, subject_id: int):
        payload = _json()
        result = self.service.retry_subject(
            dataset_id,
            subject_id,
            _owner(),
            drive_token_provider(),
            wait=bool(payload.get("wait", True)),
        )
        return jsonify(result)


dataset_controller = DatasetController()
