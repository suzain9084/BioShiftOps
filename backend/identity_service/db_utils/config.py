"""Environment settings for the identity database and token lifetimes."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ISSUER = "bioshiftops-identity"
AUDIENCE = "bioshiftops"
ROLES = ("admin", "researcher", "viewer")


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def data_dir() -> Path:
    raw = os.environ.get("BIOSHIFT_DATA_DIR") or os.environ.get("IDENTITY_DATA_DIR")
    path = Path(raw) if raw else _project_root() / "data"
    return path.resolve()


def database_url() -> str:
    override = os.environ.get("IDENTITY_DATABASE_URL")
    if override:
        return override
    path = data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return "sqlite:///" + (path / "identity.db").as_posix()


def jwt_secret() -> str:
    secret = os.environ.get("IDENTITY_JWT_SECRET", "bioshiftops-dev-identity-secret-change-me")
    if len(secret) < 16:
        raise RuntimeError("IDENTITY_JWT_SECRET must be at least 16 characters.")
    return secret


def _seconds(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = int(raw)
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive number of seconds.")
    return value


def access_ttl_seconds() -> int:
    return _seconds("IDENTITY_ACCESS_TTL_SECONDS", 900)


def refresh_ttl_seconds() -> int:
    return _seconds("IDENTITY_REFRESH_TTL_SECONDS", 7 * 24 * 60 * 60)


def state_ttl_seconds() -> int:
    return _seconds("IDENTITY_OAUTH_STATE_TTL_SECONDS", 600)


def google_client_id() -> str:
    return os.environ.get("IDENTITY_GOOGLE_CLIENT_ID", "").strip()


def google_client_secret() -> str:
    return os.environ.get("IDENTITY_GOOGLE_CLIENT_SECRET", "").strip()


def google_redirect_uri() -> str:
    return os.environ.get(
        "IDENTITY_GOOGLE_REDIRECT_URI",
        "http://localhost:8090/api/auth/oauth/google/callback",
    ).strip()


def oauth_success_redirect() -> str:
    return os.environ.get("IDENTITY_OAUTH_SUCCESS_REDIRECT", "").strip()


def google_configured() -> bool:
    return bool(google_client_id() and google_client_secret() and google_redirect_uri())
