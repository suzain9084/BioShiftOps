import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
import logging

from dataset_service.db_utils.database import apply_database_config, db
from dataset_service.service.errors import DatasetError

_SERVICE_ROOT = Path(__file__).resolve().parent
load_dotenv(_SERVICE_ROOT / ".env", override=False)
load_dotenv(_SERVICE_ROOT.parent / ".env", override=False)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("flask.request")

DATASET_SERVICE_PORT = os.getenv("DATASET_SERVICE_PORT", "8002")
FLASK_DEBUG = os.getenv("FLASK_DEBUG") == "1"


def create_app() -> Flask:
    application = Flask(__name__)
    CORS(application)
    apply_database_config(application)
    db.init_app(application)

    from dataset_service.model import dataset as dataset_models  # noqa: F401
    from dataset_service.routes.dataset_routes import dataset_routes

    application.register_blueprint(dataset_routes)

    @application.errorhandler(DatasetError)
    def handle_dataset(exc: DatasetError):
        body = {"detail": exc.message}
        if exc.issues:
            body["errors"] = exc.issues
        return jsonify(body), exc.status_code

    @application.before_request
    def before_request_logging():
        logger.info("--> Incoming Request: %s %s", request.method, request.path)

    @application.after_request
    def after_request_logging(response):
        logger.info("<-- Response: %s %s | Status: %s", request.method, request.path, response.status)
        return response

    with application.app_context():
        db.create_all()
        from dataset_service.db_utils.database import align_added_columns, align_legacy_datasets

        align_legacy_datasets()
        align_added_columns()
        try:
            from dataset_service.service.backfill import import_local_reports

            import_local_reports()
        except Exception:
            logging.getLogger(__name__).exception("Could not import local lineage")
    return application


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(DATASET_SERVICE_PORT), debug=FLASK_DEBUG)
