from flask import Blueprint

from drift_service.controller.drift_controller import drift_controller

drift_routes = Blueprint("drift_routes", __name__)


@drift_routes.get("/api/drift/health")
def health():
    return drift_controller.health()


@drift_routes.get("/api/drift")
def list_runs():
    return drift_controller.list_runs()


@drift_routes.post("/api/drift")
def run_drift():
    return drift_controller.run_drift()


@drift_routes.get("/api/drift/heatmap")
def heatmap():
    return drift_controller.heatmap()


@drift_routes.get("/api/drift/<int:drift_id>")
def get_run(drift_id: int):
    return drift_controller.get_run(drift_id)


@drift_routes.post("/api/shift/sweep")
def sweep():
    return drift_controller.sweep()


@drift_routes.get("/api/analysis/association")
def association():
    return drift_controller.association()


@drift_routes.get("/api/analysis/robustness")
def robustness():
    return drift_controller.robustness()


@drift_routes.get("/api/validations")
def list_validations():
    return drift_controller.list_validations()


@drift_routes.post("/api/models/<int:model_version_id>/validate")
def validate(model_version_id: int):
    return drift_controller.validate(model_version_id)
