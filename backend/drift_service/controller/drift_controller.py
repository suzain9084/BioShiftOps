import os

import httpx
from flask import jsonify, request

from drift_service.service import runs
from drift_service.service.constants import CODE_VERSION
from drift_service.service.errors import DriftError
from drift_service.view.drift_view import DriftView


def _owner() -> str:
    header = (request.headers.get("X-User-Id") or "").strip()
    if header:
        return header
    authorization = request.headers.get("Authorization", "").strip()
    if not authorization:
        raise DriftError("Authentication required", 401)
    base = os.getenv("IDENTITY_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    try:
        response = httpx.get(
            f"{base}/api/auth/verify",
            headers={"Authorization": authorization},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise DriftError("Authentication required", 401) from exc
    if response.status_code != 200:
        raise DriftError("Authentication required", 401)
    user_id = (response.headers.get("X-User-Id") or "").strip()
    if not user_id:
        body = response.json() if response.content else {}
        user_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
    if not user_id:
        raise DriftError("Authentication required", 401)
    return user_id


def _json() -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise DriftError("Request body must be a JSON object.")
    return payload


def _required_int(payload: dict, field: str) -> int:
    if payload.get(field) in (None, ""):
        raise DriftError(f"{field} is required.")
    try:
        return int(payload[field])
    except (TypeError, ValueError) as exc:
        raise DriftError(f"{field} must be an integer.") from exc


class DriftController:
    def health(self):
        return jsonify({"status": "ok", "name": "drift", "version": CODE_VERSION})

    def run_drift(self):
        owner = _owner()
        run = runs.run_drift(owner, _json())
        return jsonify(DriftView.run(run, runs.metrics_for(run.id))), 201

    def list_runs(self):
        owner = _owner()
        return jsonify([DriftView.run(row) for row in runs.list_runs(owner)])

    def get_run(self, drift_id: int):
        owner = _owner()
        run = runs.get_run(owner, drift_id)
        return jsonify(DriftView.run(run, runs.metrics_for(run.id)))

    def heatmap(self):
        return jsonify(runs.heatmap(_owner()))

    def sweep(self):
        return jsonify(runs.run_sweep(_owner(), _json()))

    def association(self):
        return jsonify(runs.association(_owner()))

    def robustness(self):
        return jsonify({"models": runs.robustness(_owner())})

    def validate(self, model_version_id: int):
        payload = _json()
        validation = runs.validate_model(_owner(), model_version_id, _required_int(payload, "target_dataset_version_id"))
        return jsonify(DriftView.validation(validation)), 201

    def list_validations(self):
        return jsonify([DriftView.validation(row) for row in runs.list_validations(_owner())])


drift_controller = DriftController()
