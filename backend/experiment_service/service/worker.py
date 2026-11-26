"""Background training jobs. The API process hosts the worker."""

from __future__ import annotations

import logging
import os
import threading

from flask import has_app_context

from experiment_service.db_utils.database import db
from experiment_service.model.experiment import Job, utcnow

logger = logging.getLogger("experiment.worker")

_stop = threading.Event()
_thread: threading.Thread | None = None
_app = None


def worker_enabled() -> bool:
    return os.getenv("EXPERIMENT_WORKER", "1") != "0"


def start_worker(application) -> None:
    global _thread, _app
    _app = application
    if not worker_enabled():
        return
    if os.getenv("FLASK_DEBUG") == "1" and os.getenv("WERKZEUG_RUN_MAIN") != "true":
        return
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="experiment-worker", daemon=True)
    _thread.start()


def stop_worker() -> None:
    _stop.set()


def drain_once() -> bool:
    """Run the oldest queued training job. Returns False when the queue is empty."""
    job_id = _next_job_id()
    if job_id is None:
        return False
    execute_job(job_id)
    return True


def execute_job(job_id: int) -> None:
    def _run() -> None:
        job = db.session.get(Job, int(job_id))
        if job is None or job.status != "QUEUED":
            return
        job.status = "RUNNING"
        job.started_at = utcnow()
        db.session.commit()
        experiment_id = job.experiment_id
        try:
            from experiment_service.service.experiments import run_experiment

            experiment = run_experiment(experiment_id)
            job = db.session.get(Job, int(job_id))
            job.status = "COMPLETED" if experiment.status == "COMPLETED" else "FAILED"
            job.error_message = experiment.error_message or ""
            job.result_json = {"experiment_status": experiment.status}
        except Exception as exc:
            db.session.rollback()
            logger.exception("training job %s failed", job_id)
            job = db.session.get(Job, int(job_id))
            if job is None:
                return
            job.status = "FAILED"
            job.error_message = str(exc)
            job.result_json = {"experiment_status": "FAILED"}
        job.finished_at = utcnow()
        db.session.commit()

    if has_app_context():
        _run()
        return
    with _application().app_context():
        _run()


def _loop() -> None:
    while not _stop.is_set():
        job_id = None
        try:
            with _application().app_context():
                job_id = _next_job_id()
        except Exception:
            logger.exception("training job poll failed")
        if job_id is not None:
            try:
                execute_job(job_id)
            except Exception:
                logger.exception("training job %s crashed", job_id)
        _stop.wait(0.5)


def _next_job_id() -> int | None:
    job = db.session.query(Job).filter_by(status="QUEUED", job_type="experiment").order_by(Job.id.asc()).first()
    if job is None:
        return None
    return int(job.id)


def _application():
    if _app is not None:
        return _app
    from experiment_service.app import app

    return app
