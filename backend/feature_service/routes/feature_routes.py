from flask import Blueprint

from feature_service.controller.feature_controller import feature_controller

feature_routes = Blueprint("feature_routes", __name__)

@feature_routes.get("/api/features/health")
def health():
    return feature_controller.health()

@feature_routes.get("/api/features/pipelines")
def list_pipelines():
    return feature_controller.list_pipelines()

@feature_routes.post("/api/features/pipelines")
def create_pipeline():
    return feature_controller.create_pipeline()

@feature_routes.get("/api/features")
def list_artifacts():
    return feature_controller.list_artifacts()

@feature_routes.post("/api/features/extract")
def extract():
    return feature_controller.extract()

@feature_routes.post("/api/features/cache")
def cache():
    return feature_controller.cache()

@feature_routes.post("/api/features/perturb")
def perturb():
    return feature_controller.perturb()

@feature_routes.post("/api/features/benchmarks/scalability")
def benchmark():
    return feature_controller.benchmark()

@feature_routes.get("/api/features/overview")
def overview():
    return feature_controller.overview()

@feature_routes.get("/api/features/distribution")
def distribution():
    return feature_controller.distribution()

@feature_routes.get("/api/features/correlation")
def correlation():
    return feature_controller.correlation()

@feature_routes.get("/api/features/importance")
def importance():
    return feature_controller.importance()
