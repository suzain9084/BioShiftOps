from flask import Blueprint

from experiment_service.controller.experiment_controller import experiment_controller

experiment_routes = Blueprint("experiment_routes", __name__)


@experiment_routes.get("/api/experiments/health")
def health():
    return experiment_controller.health()


@experiment_routes.get("/api/experiments")
def list_experiments():
    return experiment_controller.list_experiments()


@experiment_routes.post("/api/experiments")
def create_experiment():
    return experiment_controller.create_experiment()


@experiment_routes.get("/api/experiments/jobs")
def list_jobs():
    return experiment_controller.list_jobs()


@experiment_routes.get("/api/experiments/jobs/<int:job_id>")
def get_job(job_id: int):
    return experiment_controller.get_job(job_id)


@experiment_routes.get("/api/experiments/<int:experiment_id>")
def get_experiment(experiment_id: int):
    return experiment_controller.get_experiment(experiment_id)


@experiment_routes.get("/api/experiments/<int:experiment_id>/metrics")
def metrics(experiment_id: int):
    return experiment_controller.metrics(experiment_id)


@experiment_routes.get("/api/experiments/<int:experiment_id>/logs")
def logs(experiment_id: int):
    return experiment_controller.logs(experiment_id)


@experiment_routes.get("/api/experiments/<int:experiment_id>/lineage")
def experiment_lineage(experiment_id: int):
    return experiment_controller.experiment_lineage(experiment_id)


@experiment_routes.post("/api/experiments/<int:experiment_id>/reproduce")
def reproduce(experiment_id: int):
    return experiment_controller.reproduce(experiment_id)


@experiment_routes.get("/api/models")
def list_models():
    return experiment_controller.list_models()


@experiment_routes.post("/api/models")
def register_model():
    return experiment_controller.register_model()


@experiment_routes.get("/api/models/compare")
def compare_models():
    return experiment_controller.compare_models()


@experiment_routes.get("/api/models/<int:model_version_id>")
def get_model(model_version_id: int):
    return experiment_controller.get_model(model_version_id)


@experiment_routes.get("/api/models/<int:model_version_id>/lineage")
def model_lineage(model_version_id: int):
    return experiment_controller.model_lineage(model_version_id)


@experiment_routes.post("/api/models/<int:model_version_id>/status")
def set_status(model_version_id: int):
    return experiment_controller.set_status(model_version_id)
