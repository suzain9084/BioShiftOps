"""Start every BioShiftOps backend service from one command.

From the backend directory:

    python runner.py

Each service stays on its own port. Ctrl+C stops all of them.
"""

from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent

SERVICES = (
    ("identity", "identity_service.app", "IDENTITY_SERVICE_PORT", 8001),
    ("dataset", "dataset_service.app", "DATASET_SERVICE_PORT", 8002),
    ("feature", "feature_service.app", "FEATURE_SERVICE_PORT", 8003),
    ("experiment", "experiment_service.app", "EXPERIMENT_SERVICE_PORT", 8004),
    ("drift", "drift_service.app", "DRIFT_SERVICE_PORT", 8005),
)


def serve(module_name: str, port: int) -> None:
    """Run one Flask app in this process.

    The reloader stays off so each service is a single process. The experiment
    worker skips startup unless WERKZEUG_RUN_MAIN is set, so that flag is on
    only while the app is created. Leaving it set makes Werkzeug look for a
    reloader socket that this process does not have.
    """
    os.chdir(BACKEND_ROOT)
    if str(BACKEND_ROOT) not in sys.path:
        sys.path.insert(0, str(BACKEND_ROOT))
    debug = os.getenv("FLASK_DEBUG") == "1"
    os.environ["WERKZEUG_RUN_MAIN"] = "true"
    module = importlib.import_module(module_name)
    os.environ.pop("WERKZEUG_RUN_MAIN", None)
    module.app.run(host="0.0.0.0", port=port, debug=debug, use_reloader=False)


def _service_port(port_env: str, default_port: int) -> int:
    raw = os.getenv(port_env, str(default_port))
    return int(raw)


def _spawn(module_name: str, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    command = [
        sys.executable,
        str(BACKEND_ROOT / "runner.py"),
        "--service",
        module_name,
        "--port",
        str(port),
    ]
    return subprocess.Popen(command, cwd=BACKEND_ROOT, env=env)


def _stop(processes: list[tuple[str, subprocess.Popen]]) -> None:
    for name, process in processes:
        if process.poll() is None:
            print(f"stopping {name}", flush=True)
            process.terminate()
    deadline = time.monotonic() + 8
    for name, process in processes:
        remaining = max(0.1, deadline - time.monotonic())
        try:
            process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            print(f"killing {name}", flush=True)
            process.kill()
            process.wait(timeout=3)


def run_all() -> int:
    load_dotenv(BACKEND_ROOT / ".env", override=False)
    # Feature, experiment, and drift copy lineage here. Docker sets this URL;
    # a local runner has to as well, or the lineage page only has the model.
    dataset_port = _service_port("DATASET_SERVICE_PORT", 8002)
    os.environ.setdefault("DATASET_SERVICE_URL", f"http://127.0.0.1:{dataset_port}")
    processes: list[tuple[str, subprocess.Popen]] = []
    try:
        for name, module_name, port_env, default_port in SERVICES:
            port = _service_port(port_env, default_port)
            process = _spawn(module_name, port)
            processes.append((name, process))
            print(f"started {name} on http://127.0.0.1:{port} (pid {process.pid})", flush=True)

        while True:
            for name, process in processes:
                code = process.poll()
                if code is None:
                    continue
                print(f"{name} exited with code {code}", flush=True)
                return code if code else 1
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("\nshutting down", flush=True)
        return 0
    finally:
        _stop(processes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run all BioShiftOps backend services.")
    parser.add_argument("--service", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.service:
        serve(args.service, args.port)
        return 0
    return run_all()


if __name__ == "__main__":
    raise SystemExit(main())
