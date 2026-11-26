"""Session helpers for the identity database.

The Flask app owns the engine. Tests call ``reset_engine`` after pointing
``IDENTITY_DATABASE_URL`` at a fresh sqlite file, and ``open_session`` when
they need to read rows outside a request.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from shared.utils.db_utils import db

_SERVICE_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_ROOT = _SERVICE_ROOT.parent


def load_identity_env() -> None:
    load_dotenv(_SERVICE_ROOT / ".env", override=False)
    load_dotenv(_BACKEND_ROOT / ".env", override=False)

load_identity_env()


def database_url() -> str:
    load_identity_env()
    return (
        os.getenv("IDENTITY_DATABASE_URL")
        or os.getenv("IDENTITY_CONNECTION_STRING")
        or "sqlite:///identity.db"
    )


def apply_database_config(app) -> None:
    url = database_url()
    app.config["SQLALCHEMY_DATABASE_URI"] = url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    if url.startswith("sqlite"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"check_same_thread": False}}


def open_session():
    """Return a session that the caller closes. It is not the request session."""
    return db.session.session_factory()


def reset_engine() -> None:
    """Point the Flask app at the current database URL and recreate its tables.

    ``init_app`` builds the engine once. Tests change ``IDENTITY_DATABASE_URL``
    per case, so the cached engine has to be replaced.
    """
    app_mod = sys.modules.get("identity_service.app")
    if app_mod is None or not hasattr(app_mod, "app"):
        return
    application = app_mod.app
    apply_database_config(application)
    with application.app_context():
        db.session.remove()
        engines = db._app_engines.get(application, {})
        for engine in list(engines.values()):
            engine.dispose()
        engines.clear()
        options = {"url": application.config["SQLALCHEMY_DATABASE_URI"]}
        options.update(application.config.get("SQLALCHEMY_ENGINE_OPTIONS") or {})
        options.setdefault("echo", application.config.get("SQLALCHEMY_ECHO", False))
        db._apply_driver_defaults(options, application)
        engines[None] = db._make_engine(None, options, application)
        db._app_engines[application] = engines
        import identity_service.model.user  # noqa: F401

        db.drop_all()
        db.create_all()
