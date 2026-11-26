import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
import logging

from experiment_service.db_utils.database import apply_database_config, db
from experiment_service.service.errors import ExperimentError

_SERVICE_ROOT = Path(__file__).resolve().parent
load_dotenv(_SERVICE_ROOT / ".env", override=False)
load_dotenv(_SERVICE_ROOT.parent / ".env", override=False)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("flask.request")

EXPERIMENT_SERVICE_PORT = os.getenv("EXPERIMENT_SERVICE_PORT", "8004")
FLASK_DEBUG = os.getenv("FLASK_DEBUG") == "1"


def create_app() -> Flask:
    application = Flask(__name__)
    CORS(application)
    apply_database_config(application)
    db.init_app(application)

    from experiment_service.model import experiment as experiment_models  # noqa: F401
    from experiment_service.routes.experiment_routes import experiment_routes

    application.register_blueprint(experiment_routes)

    @application.errorhandler(ExperimentError)
    def handle_experiment(exc: ExperimentError):
        return jsonify({"detail": exc.message}), exc.status_code

    @application.before_request
    def before_request_logging():
        logger.info("--> Incoming Request: %s %s", request.method, request.path)

    @application.after_request
    def after_request_logging(response):
        logger.info("<-- Response: %s %s | Status: %s", request.method, request.path, response.status)
        return response

    with application.app_context():
        db.create_all()

    from experiment_service.service.worker import start_worker

    start_worker(application)
    return application


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(EXPERIMENT_SERVICE_PORT), debug=FLASK_DEBUG)
