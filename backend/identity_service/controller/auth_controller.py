"""HTTP-facing actions. Routes stay thin and this module shapes responses."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from identity_service.db_utils.config import oauth_success_redirect
from identity_service.model.schemas import LogoutRequest, RefreshRequest, RoleUpdate
from identity_service.service import auth_service, oauth
from identity_service.service.errors import IdentityError


def refresh(db: Session, payload: RefreshRequest) -> dict:
    return auth_service.refresh(db, payload.refresh_token)


def logout(db: Session, request: Request, payload: LogoutRequest) -> dict:
    return auth_service.logout(db, request.headers.get("authorization"), payload.refresh_token)


def me(db: Session, request: Request) -> dict:
    return auth_service.current_user(db, request.headers.get("authorization"))


def verify(db: Session, request: Request) -> JSONResponse:
    user = auth_service.authenticate_header(db, request.headers.get("authorization"))
    body = auth_service.public_user(db, user)
    return JSONResponse(
        content=body,
        headers={
            "X-User-Id": str(body["id"]),
            "X-User-Role": body["role"],
            "X-User-Email": body["email"],
        },
    )


def list_users(db: Session, request: Request) -> list[dict]:
    return auth_service.list_users(db, request.headers.get("authorization"))


def set_role(db: Session, request: Request, user_id: int, payload: RoleUpdate) -> dict:
    return auth_service.set_role(db, request.headers.get("authorization"), user_id, payload.role)


def google_start() -> dict:
    return oauth.authorization_url()


def google_callback(db: Session, code: str | None, state: str | None, error: str | None):
    if error:
        raise IdentityError("Google sign-in was cancelled.", 400)
    if not code or not state:
        raise IdentityError("Google sign-in did not return a code.", 400)
    tokens = oauth.finish(db, code, state)
    target = oauth_success_redirect()
    if not target:
        return tokens
    fragment = urlencode(
        {
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
            "token_type": "bearer",
            "expires_in": tokens["expires_in"],
        }
    )
    return RedirectResponse(url=f"{target}#{fragment}", status_code=302)
