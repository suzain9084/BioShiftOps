from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import timedelta
from urllib.parse import urlparse

import jwt

from identity_service.model.user import AuthFamily, OAuthAccount, OAuthState, RefreshToken, User, utcnow
from identity_service.service.oauth import OAuthError, authorization_url, exchange_code, fetch_profile
from identity_service.view.indentity_view import IdentityView
from shared.utils.db_utils import db

ISSUER = "bioshiftops-identity"
AUDIENCE = "bioshiftops"
ACCESS_MINUTES = 15
REFRESH_DAYS = 30
STATE_MINUTES = 10

class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _secret() -> str:
    value = os.getenv("IDENTITY_JWT_SECRET", "")
    if len(value) < 32:
        raise AuthError("Identity signing is not configured", 500)
    return value


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _drive_connected(user: User) -> bool:
    account = user.oauth_account
    return bool(account and account.refresh_token)


def _allowed_return_to(value: str) -> bool:
    configured = os.getenv("IDENTITY_OAUTH_SUCCESS_REDIRECT", "").strip()
    if configured and value == configured:
        return True
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme == "http"
        and host in {"localhost", "127.0.0.1"}
        and parsed.path == "/auth/callback"
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
    )


def _clean_return_to(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if not _allowed_return_to(value):
        raise AuthError("Sign-in return address is not allowed", 400)
    return value


class IdentityService:
    def begin_google_oauth(self, return_to: str | None = None) -> str:
        target = _clean_return_to(return_to)
        state = secrets.token_urlsafe(32)
        url = authorization_url(state)
        db.session.add(
            OAuthState(
                state=state,
                expires_at=utcnow() + timedelta(minutes=STATE_MINUTES),
                return_to=target,
            )
        )
        db.session.commit()
        return url

    def complete_google_oauth(self, code: str, state: str, error: str | None) -> tuple[dict, str | None]:
        saved = db.session.get(OAuthState, state) if state else None
        return_to = saved.return_to if saved is not None else None
        try:
            if error or not code or not state or saved is None or saved.expires_at <= utcnow():
                raise AuthError("Google sign-in could not be completed", 400)
            db.session.delete(saved)

            tokens = exchange_code(code)
            profile = fetch_profile(tokens["access_token"])
            email = str(profile.get("email") or "").strip().lower()
            subject = str(profile.get("sub") or "").strip()
            if not email or profile.get("email_verified") is not True or not subject:
                raise AuthError("Google sign-in could not be completed", 400)

            name = str(profile.get("name") or email).strip() or email
            user = self._upsert_user(email, subject, name)
            self._store_google_refresh(user, tokens.get("refresh_token"))
            db.session.flush()
            body = self._issue(user)
            db.session.commit()
            return body, return_to
        except (AuthError, OAuthError) as exc:
            exc.return_to = return_to
            raise

    def authenticate(self, access_token: str) -> User:
        user, _family = self._session_from_access(access_token)
        return user

    def refresh(self, raw_refresh: str) -> dict:
        row = self._refresh_row(raw_refresh)
        if row is None or row.expires_at <= utcnow():
            raise AuthError("Authentication required", 401)
        if row.revoked or row.family.revoked:
            row.family.revoked = True
            db.session.commit()
            raise AuthError("Authentication required", 401)

        row.revoked = True
        user = db.session.get(User, row.family.user_id)
        if user is None:
            row.family.revoked = True
            db.session.commit()
            raise AuthError("Authentication required", 401)
        body = self._issue(user, row.family)
        db.session.commit()
        return body

    def logout(self, access_token: str, raw_refresh: str) -> None:
        user, family = self._session_from_access(access_token)
        row = self._refresh_row(raw_refresh)
        if row is None or row.family.user_id != user.id:
            raise AuthError("Authentication required", 401)
        family.revoked = True
        row.family.revoked = True
        db.session.commit()

    def public_user(self, user: User) -> dict:
        return IdentityView.user(user, _drive_connected(user))

    def _upsert_user(self, email: str, subject: str, name: str) -> User:
        user = db.session.query(User).filter_by(google_sub=subject).one_or_none()
        if user is None:
            taken = db.session.query(User).filter_by(email=email).one_or_none()
            if taken is not None:
                raise AuthError("This email is already linked to another Google account", 409)
            user = User(email=email, name=name, google_sub=subject)
            db.session.add(user)
            db.session.flush()
            return user
        if user.email != email:
            taken = db.session.query(User).filter(User.email == email, User.id != user.id).one_or_none()
            if taken is not None:
                raise AuthError("This email is already linked to another Google account", 409)
            user.email = email
        user.name = name
        return user

    def _store_google_refresh(self, user: User, refresh_token: str | None) -> None:
        if user.oauth_account is None:
            user.oauth_account = OAuthAccount(provider="google", refresh_token=refresh_token or None)
            return
        if refresh_token:
            user.oauth_account.refresh_token = refresh_token

    def _issue(self, user: User, family: AuthFamily | None = None) -> dict:
        if family is None:
            family = AuthFamily(id=str(uuid.uuid4()), user_id=user.id, revoked=False)
            db.session.add(family)
            db.session.flush()
        raw_refresh = secrets.token_urlsafe(32)
        db.session.add(
            RefreshToken(
                family_id=family.id,
                token_hash=_hash_token(raw_refresh),
                revoked=False,
                expires_at=utcnow() + timedelta(days=REFRESH_DAYS),
            )
        )
        access = jwt.encode(
            {
                "sub": str(user.id),
                "email": user.email,
                "type": "access",
                "iss": ISSUER,
                "aud": AUDIENCE,
                "jti": str(uuid.uuid4()),
                "fid": family.id,
                "iat": utcnow(),
                "exp": utcnow() + timedelta(minutes=ACCESS_MINUTES),
            },
            _secret(),
            algorithm="HS256",
        )
        return IdentityView.session(user, _drive_connected(user), access, raw_refresh)

    def _session_from_access(self, access_token: str) -> tuple[User, AuthFamily]:
        if not access_token:
            raise AuthError("Authentication required", 401)
        try:
            payload = jwt.decode(
                access_token,
                _secret(),
                algorithms=["HS256"],
                audience=AUDIENCE,
                issuer=ISSUER,
            )
        except jwt.PyJWTError as exc:
            raise AuthError("Authentication required", 401) from exc
        if payload.get("type") != "access" or not payload.get("fid"):
            raise AuthError("Authentication required", 401)
        family = db.session.get(AuthFamily, payload["fid"])
        if family is None or family.revoked or str(family.user_id) != str(payload.get("sub")):
            raise AuthError("Authentication required", 401)
        user = db.session.get(User, family.user_id)
        if user is None:
            raise AuthError("Authentication required", 401)
        return user, family

    def _refresh_row(self, raw_refresh: str) -> RefreshToken | None:
        if not raw_refresh:
            return None
        return db.session.query(RefreshToken).filter_by(token_hash=_hash_token(raw_refresh)).one_or_none()
