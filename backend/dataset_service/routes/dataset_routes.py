from flask import Blueprint

from dataset_service.controller.dataset_controller import dataset_controller

dataset_routes = Blueprint("dataset_routes", __name__)


@dataset_routes.get("/api/datasets/health")
def health():
    return dataset_controller.health()


@dataset_routes.get("/api/datasets/schema")
def schema():
    return dataset_controller.schema()


@dataset_routes.post("/api/datasets/drive/folders")
def browse():
    return dataset_controller.browse()


@dataset_routes.post("/api/datasets")
def register():
    return dataset_controller.register()


@dataset_routes.get("/api/datasets")
def list_datasets():
    return dataset_controller.list_datasets()


@dataset_routes.get("/api/datasets/<int:dataset_id>")
def get_dataset(dataset_id: int):
    return dataset_controller.get_dataset(dataset_id)


@dataset_routes.get("/api/datasets/<int:dataset_id>/manifest")
def manifest(dataset_id: int):
    return dataset_controller.manifest(dataset_id)


@dataset_routes.post("/api/datasets/<int:dataset_id>/manifest")
def replace_manifest(dataset_id: int):
    return dataset_controller.replace_manifest(dataset_id)


@dataset_routes.post("/api/datasets/<int:dataset_id>/sync")
def sync(dataset_id: int):
    return dataset_controller.sync(dataset_id)


@dataset_routes.get("/api/datasets/<int:dataset_id>/subjects")
def subjects(dataset_id: int):
    return dataset_controller.subjects(dataset_id)


@dataset_routes.get("/api/datasets/<int:dataset_id>/signals")
def signals(dataset_id: int):
    return dataset_controller.signals(dataset_id)


@dataset_routes.get("/api/datasets/<int:dataset_id>/files")
def files(dataset_id: int):
    return dataset_controller.files(dataset_id)


@dataset_routes.get("/api/datasets/<int:dataset_id>/syncs")
def syncs(dataset_id: int):
    return dataset_controller.syncs(dataset_id)


@dataset_routes.post("/api/datasets/<int:dataset_id>/subjects/<int:subject_id>/retry")
def retry(dataset_id: int, subject_id: int):
    return dataset_controller.retry(dataset_id, subject_id)


@dataset_routes.post("/api/datasets/<int:dataset_id>/quality")
def score_quality(dataset_id: int):
    return dataset_controller.quality(dataset_id)


@dataset_routes.get("/api/datasets/<int:dataset_id>/quality")
def latest_quality(dataset_id: int):
    return dataset_controller.latest_quality(dataset_id)


@dataset_routes.post("/api/datasets/<int:dataset_id>/verify")
def verify(dataset_id: int):
    return dataset_controller.verify(dataset_id)


@dataset_routes.get("/api/datasets/dashboard")
def dashboard():
    return dataset_controller.dashboard()


@dataset_routes.get("/api/datasets/audit")
def audits():
    return dataset_controller.audits()


@dataset_routes.post("/api/datasets/audit")
def record_audit():
    return dataset_controller.record_audit()


@dataset_routes.post("/api/datasets/lineage")
def record_lineage():
    return dataset_controller.record_lineage()


@dataset_routes.get("/api/datasets/lineage")
def lineage():
    return dataset_controller.lineage()


@dataset_routes.get("/api/datasets/lineage/affected")
def affected():
    return dataset_controller.affected()
