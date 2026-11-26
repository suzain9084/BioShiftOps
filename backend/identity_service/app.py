import os

from flask import Flask, jsonify, request
from flask_cors import CORS
import logging
from identity_service.db_utils.database import apply_database_config, load_identity_env
from identity_service.service.identity_service import AuthError
from identity_service.service.oauth import OAuthError
from shared.utils.db_utils import db, migrate

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("flask.request")
load_identity_env()

IDENTITY_SERVICE_PORT = os.getenv("IDENTITY_SERVICE_PORT", "8001")
FLASK_DEBUG = os.getenv("FLASK_DEBUG") == "1"

def create_app() -> Flask:
    application = Flask(__name__)
    CORS(application)
    apply_database_config(application)

    db.init_app(application)
    migrate.init_app(application, db)

    from identity_service.model import AuthFamily, OAuthAccount, OAuthState, RefreshToken, User
    from identity_service.routes.identity_routes import identity_routes

    application.register_blueprint(identity_routes)

    @application.errorhandler(AuthError)
    def handle_auth(exc: AuthError):
        return jsonify({"detail": exc.message}), exc.status_code

    @application.errorhandler(OAuthError)
    def handle_oauth(exc: OAuthError):
        return jsonify({"detail": exc.message}), exc.status_code


    @application.before_request
    def before_request_logging():
        headers = {key: value for key, value in request.headers.items()}
        logger.info(f"--> Incoming Request: {request.method} {request.path} | Headers: {headers}")

    @application.after_request
    def after_request_logging(response):
        logger.info(f"<-- Response: {request.method} {request.path} | Status: {response.status}")
        return response

    return application


app = create_app()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(IDENTITY_SERVICE_PORT), debug=FLASK_DEBUG)
