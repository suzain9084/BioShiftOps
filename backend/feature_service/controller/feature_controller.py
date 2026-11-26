import os

import httpx
from flask import jsonify, request

from feature_service.service.benchmark import scalability_benchmark
from feature_service.service.constants import CODE_VERSION
from feature_service.service.errors import FeatureError
from feature_service.service.store import FeatureStore
from feature_service.view.feature_view import FeatureView


def _owner() -> str:
    header = (request.headers.get("X-User-Id") or "").strip()
    if header:
        return header
    authorization = request.headers.get("Authorization", "").strip()
    if not authorization:
        raise FeatureError("Authentication required", 401)
    base = os.getenv("IDENTITY_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    try:
        response = httpx.get(
            f"{base}/api/auth/verify",
            headers={"Authorization": authorization},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise FeatureError("Authentication required", 401) from exc
    if response.status_code != 200:
        raise FeatureError("Authentication required", 401)
    user_id = (response.headers.get("X-User-Id") or "").strip()
    if not user_id:
        body = response.json() if response.content else {}
        user_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
    if not user_id:
        raise FeatureError("Authentication required", 401)
    return user_id


def _json() -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise FeatureError("Request body must be a JSON object.")
    return payload


def _required_int(payload: dict, field: str) -> int:
    if payload.get(field) in (None, ""):
        raise FeatureError(f"{field} is required.")
    try:
        return int(payload[field])
    except (TypeError, ValueError) as exc:
        raise FeatureError(f"{field} must be an integer.") from exc


def _query_int(name: str, required: bool = True) -> int | None:
    raw = request.args.get(name)
    if raw in (None, ""):
        if required:
            raise FeatureError(f"{name} is required.")
        return None
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise FeatureError(f"{name} must be an integer.") from exc


class FeatureController:
    def __init__(self):
        self.service = FeatureStore()

    def health(self):
        return jsonify({"status": "ok", "name": "feature", "version": CODE_VERSION})

    def list_pipelines(self):
        rows = self.service.list_pipelines(_owner())
        return jsonify([FeatureView.pipeline(row) for row in rows])

    def create_pipeline(self):
        row = self.service.create_pipeline(_owner(), _json())
        return jsonify(FeatureView.pipeline(row)), 201

    def list_artifacts(self):
        owner = _owner()
        rows = self.service.list_artifacts(owner, _query_int("dataset_id", required=False), _query_int("pipeline_version_id", required=False))
        pipelines = {row.id: row for row in self.service.list_pipelines(owner)}
        return jsonify([FeatureView.artifact(row, pipelines.get(row.pipeline_version_id)) for row in rows])

    def extract(self):
        owner = _owner()
        payload = _json()
        report = self.service.extract(
            owner,
            _required_int(payload, "dataset_id"),
            _required_int(payload, "pipeline_version_id"),
            use_cache=bool(payload.get("use_cache", True)),
        )
        return jsonify(self._with_artifacts(owner, report))

    def cache(self):
        owner = _owner()
        payload = _json()
        report = self.service.cache_benefit(owner, _required_int(payload, "dataset_id"), _required_int(payload, "pipeline_version_id"))
        return jsonify(report)

    def perturb(self):
        owner = _owner()
        payload = _json()
        kind = str(payload.get("kind") or "").strip()
        if kind == "drop_modality" and not str(payload.get("modality") or "").strip():
            raise FeatureError("modality is required when dropping a modality.")
        try:
            severity = float(payload.get("severity", 0.2))
        except (TypeError, ValueError) as exc:
            raise FeatureError("severity must be a number.") from exc
        try:
            seed = int(payload.get("seed", 0))
        except (TypeError, ValueError) as exc:
            raise FeatureError("seed must be an integer.") from exc
        report = self.service.perturb(
            owner,
            _required_int(payload, "dataset_id"),
            _required_int(payload, "pipeline_version_id"),
            {
                "kind": kind,
                "severity": severity,
                "modality": payload.get("modality"),
                "seed": seed,
                "feature": payload.get("feature"),
            },
        )
        return jsonify(report)

    def benchmark(self):
        _owner()
        payload = _json()
        counts = payload.get("n_subjects")
        if counts is not None and not isinstance(counts, list):
            raise FeatureError("n_subjects must be a list of integers.")
        try:
            duration = float(payload.get("duration_sec") or 12)
        except (TypeError, ValueError) as exc:
            raise FeatureError("duration_sec must be a number.") from exc
        return jsonify(scalability_benchmark(counts, duration))

    def overview(self):
        owner = _owner()
        return jsonify(self.service.overview(owner, _query_int("dataset_id"), _query_int("pipeline_version_id")))

    def distribution(self):
        owner = _owner()
        feature = (request.args.get("feature") or "").strip()
        return jsonify(
            self.service.distribution(owner, _query_int("dataset_id"), _query_int("pipeline_version_id"), feature)
        )

    def correlation(self):
        owner = _owner()
        method = (request.args.get("method") or "pearson").strip().lower()
        group = (request.args.get("group") or "").strip()
        return jsonify(self.service.correlation(owner, _query_int("dataset_id"), _query_int("pipeline_version_id"), method, group))

    def importance(self):
        owner = _owner()
        return jsonify(self.service.importance(owner, _query_int("dataset_id"), _query_int("pipeline_version_id")))

    def _with_artifacts(self, owner: str, report: dict) -> dict:
        artifacts = report.pop("artifacts", [])
        pipelines = {row.id: row for row in self.service.list_pipelines(owner)}
        report["artifacts"] = [FeatureView.artifact(row, pipelines.get(row.pipeline_version_id)) for row in artifacts]
        return report


feature_controller = FeatureController()
