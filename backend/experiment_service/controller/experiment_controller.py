import os

import httpx
from flask import jsonify, request

from experiment_service.service.constants import CODE_VERSION
from experiment_service.service.errors import ExperimentError
from experiment_service.service import experiments
from experiment_service.view.experiment_view import ExperimentView


def _owner() -> str:
    header = (request.headers.get("X-User-Id") or "").strip()
    if header:
        return header
    authorization = request.headers.get("Authorization", "").strip()
    if not authorization:
        raise ExperimentError("Authentication required", 401)
    base = os.getenv("IDENTITY_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    try:
        response = httpx.get(
            f"{base}/api/auth/verify",
            headers={"Authorization": authorization},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise ExperimentError("Authentication required", 401) from exc
    if response.status_code != 200:
        raise ExperimentError("Authentication required", 401)
    user_id = (response.headers.get("X-User-Id") or "").strip()
    if not user_id:
        body = response.json() if response.content else {}
        user_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
    if not user_id:
        raise ExperimentError("Authentication required", 401)
    return user_id


def _json() -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ExperimentError("Request body must be a JSON object.")
    return payload


def _sync_flag() -> bool | None:
    raw = request.args.get("sync")
    if raw is None or str(raw).strip() == "":
        return None
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _model_ids(raw: str | None) -> list[int]:
    if raw is None or not str(raw).strip():
        raise ExperimentError("Select at least one model version.")
    found = []
    for part in str(raw).split(","):
        piece = part.strip()
        if not piece:
            continue
        try:
            found.append(int(piece))
        except ValueError as exc:
            raise ExperimentError("Model ids must be integers.") from exc
    if not found:
        raise ExperimentError("Select at least one model version.")
    return found


class ExperimentController:
    def health(self):
        from experiment_service.service.worker import worker_enabled

        return jsonify({"status": "ok", "name": "experiment", "version": CODE_VERSION, "worker": worker_enabled()})

    def list_experiments(self):
        rows = experiments.list_experiments(_owner())
        return jsonify([ExperimentView.experiment(row) for row in rows])

    def create_experiment(self):
        row = experiments.create_experiment(_owner(), _json(), sync=_sync_flag())
        return jsonify(ExperimentView.experiment(row, with_summary=True)), 201

    def get_experiment(self, experiment_id: int):
        row = experiments.get_experiment(_owner(), experiment_id)
        return jsonify(ExperimentView.experiment(row, with_summary=True))

    def metrics(self, experiment_id: int):
        rows = experiments.list_metrics(_owner(), experiment_id)
        return jsonify([ExperimentView.metric(row) for row in rows])

    def logs(self, experiment_id: int):
        rows = experiments.list_logs(_owner(), experiment_id)
        return jsonify([ExperimentView.log(row) for row in rows])

    def reproduce(self, experiment_id: int):
        return jsonify(experiments.reproduce_experiment(_owner(), experiment_id))

    def experiment_lineage(self, experiment_id: int):
        return jsonify(experiments.experiment_lineage(_owner(), experiment_id))

    def list_jobs(self):
        rows = experiments.list_jobs(_owner())
        return jsonify([ExperimentView.job(row) for row in rows])

    def get_job(self, job_id: int):
        return jsonify(ExperimentView.job(experiments.get_job(_owner(), job_id)))

    def list_models(self):
        rows = experiments.list_models(_owner())
        return jsonify([ExperimentView.model(row) for row in rows])

    def register_model(self):
        row = experiments.register_model(_owner(), _json())
        return jsonify(ExperimentView.model(row)), 201

    def compare_models(self):
        report = experiments.compare_models(_owner(), _model_ids(request.args.get("ids")))
        rows = report.pop("rows")
        report["models"] = [ExperimentView.model(row) for row in rows]
        return jsonify(report)

    def get_model(self, model_version_id: int):
        return jsonify(ExperimentView.model(experiments.get_model(_owner(), model_version_id)))

    def model_lineage(self, model_version_id: int):
        return jsonify(experiments.model_lineage(_owner(), model_version_id))

    def set_status(self, model_version_id: int):
        row = experiments.set_model_status(_owner(), model_version_id, _json().get("status", ""))
        return jsonify(ExperimentView.model(row))


experiment_controller = ExperimentController()
