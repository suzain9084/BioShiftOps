"""Session helpers for the dataset database."""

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
    raw = os.environ.get("BIOSHIFT_DATA_DIR") or os.environ.get("DATASET_DATA_DIR")
    path = Path(raw) if raw else _PROJECT_ROOT / "data"
    return path.resolve()


def database_url() -> str:
    override = os.environ.get("DATASET_DATABASE_URL")
    if override:
        return override
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    return "sqlite:///" + (root / "dataset.db").as_posix()


def apply_database_config(app) -> None:
    url = database_url()
    app.config["SQLALCHEMY_DATABASE_URI"] = url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    if url.startswith("sqlite"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"check_same_thread": False}}


def align_legacy_datasets() -> None:
    """Replace a pre-manifest datasets table so the current model can be stored.

    create_all leaves an existing table untouched. The previous datasets table
    has no Drive folder column, so registration cannot insert into it.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if not inspector.has_table("datasets"):
        return
    names = {column["name"] for column in inspector.get_columns("datasets")}
    if {"drive_root_folder_id", "version", "owner_user_id"}.issubset(names):
        return
    legacy = "datasets_legacy"
    if inspector.has_table(legacy):
        legacy = "datasets_legacy_previous"
    with db.engine.begin() as connection:
        connection.execute(text(f"ALTER TABLE datasets RENAME TO {legacy}"))
    db.create_all()


def align_added_columns() -> None:
    """Add columns introduced after a database file was first created."""
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if not inspector.has_table("normalized_signals"):
        return
    names = {column["name"] for column in inspector.get_columns("normalized_signals")}
    if "integrity_status" in names:
        return
    with db.engine.begin() as connection:
        connection.execute(text("ALTER TABLE normalized_signals ADD COLUMN integrity_status VARCHAR(40) DEFAULT 'OK'"))


def reset_engine() -> None:
    """Point the Flask app at the current database URL and recreate its tables."""
    app_mod = sys.modules.get("dataset_service.app")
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
        import dataset_service.model.dataset  # noqa: F401

        db.drop_all()
        db.create_all()
