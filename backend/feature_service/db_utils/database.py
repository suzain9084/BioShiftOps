"""Session helpers for the feature database."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

_SERVICE_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_ROOT = _SERVICE_ROOT.parent
_PROJECT_ROOT = _BACKEND_ROOT.parent


def data_dir() -> Path:
    raw = os.environ.get("BIOSHIFT_DATA_DIR") or os.environ.get("FEATURE_DATA_DIR")
    path = Path(raw) if raw else _PROJECT_ROOT / "data"
    return path.resolve()


def database_url() -> str:
    override = os.environ.get("FEATURE_DATABASE_URL")
    if override:
        return override
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    return "sqlite:///" + (root / "feature.db").as_posix()


def dataset_database_url() -> str:
    override = os.environ.get("DATASET_DATABASE_URL")
    if override:
        return override
    return "sqlite:///" + (data_dir() / "dataset.db").as_posix()


def platform_database_url() -> str:
    override = os.environ.get("BIOSHIFT_DATABASE_URL")
    if override:
        return override
    return "sqlite:///" + (data_dir() / "bioshiftops.db").as_posix()


def apply_database_config(app) -> None:
    url = database_url()
    app.config["SQLALCHEMY_DATABASE_URI"] = url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    if url.startswith("sqlite"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"check_same_thread": False}}


def reset_engine() -> None:
    """Point the Flask app at the current database URL and recreate its tables."""
    app_mod = sys.modules.get("feature_service.app")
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
        import feature_service.model.feature  # noqa: F401

        db.drop_all()
        db.create_all()
