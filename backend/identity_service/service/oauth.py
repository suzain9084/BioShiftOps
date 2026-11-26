"""Google OAuth HTTP calls.

The browser receives an authorization URL. Google's refresh token is stored
on the server and exchanged here when another service needs Drive access.
Our own login tokens never contain the Google refresh token.
"""

from __future__ import annotations

import os
from urllib.parse import urlencode

import httpx

from identity_service.model.user import OAuthAccount

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"
# drive.file only sees files this app created. Listing an existing dataset folder needs read access.
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
SCOPES = " ".join(["openid", "email", "profile", DRIVE_SCOPE])


class OAuthError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _config() -> tuple[str, str, str]:
    client_id = os.getenv("IDENTITY_GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("IDENTITY_GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = os.getenv("IDENTITY_GOOGLE_REDIRECT_URI", "").strip()
    if not client_id or not client_secret or not redirect_uri:
        raise OAuthError("Google sign-in is not configured", 503)
    return client_id, client_secret, redirect_uri


def authorization_url(state: str) -> str:
    client_id, _, redirect_uri = _config()
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


def exchange_code(code: str) -> dict:
    client_id, client_secret, redirect_uri = _config()
    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except OAuthError:
        raise
    except Exception as exc:
        raise OAuthError("Google sign-in could not be completed", 502) from exc
    if "access_token" not in payload:
        raise OAuthError("Google sign-in could not be completed", 502)
    return payload


def fetch_profile(access_token: str) -> dict:
    try:
        response = httpx.get(
            USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise OAuthError("Google sign-in could not be completed", 502) from exc
    if not isinstance(payload, dict):
        raise OAuthError("Google sign-in could not be completed", 502)
    return payload


def refresh_google_access(db, user_id: int) -> dict:
    """Turn the stored Google refresh token into a short-lived Drive access token."""
    client_id, client_secret, _ = _config()
    account = (
        db.query(OAuthAccount)
        .filter(OAuthAccount.user_id == user_id, OAuthAccount.provider == "google")
        .one_or_none()
    )
    if account is None or not account.refresh_token:
        raise OAuthError("Google Drive is not connected", 409)
    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": account.refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=15,
        )
        if response.status_code >= 400:
            expired = _expired_drive_message(response)
            if expired:
                raise OAuthError(expired, 401)
            raise OAuthError("Google Drive access could not be refreshed", 502)
        payload = response.json()
    except OAuthError:
        raise
    except Exception as exc:
        raise OAuthError("Google Drive access could not be refreshed", 502) from exc
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not token:
        raise OAuthError("Google Drive access could not be refreshed", 502)
    try:
        expires_in = int(payload.get("expires_in"))
    except (TypeError, ValueError):
        expires_in = 3600
    return {"access_token": token, "expires_in": expires_in}


def _expired_drive_message(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    code = str(payload.get("error") or "")
    description = str(payload.get("error_description") or "")
    blob = f"{code} {description}".lower()
    if code in {"invalid_grant", "invalid_token"} or "expired" in blob or "revoked" in blob:
        return "Google Drive access has expired. Sign in again."
    return None


def google_drive_access_token(db, user_id: int) -> str:
    """Turn the stored Google refresh token into a short-lived Drive access token."""
    return refresh_google_access(db, user_id)["access_token"]
