"""Sessions issued after Google sign-in, plus role changes."""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from identity_service.db_utils.config import ROLES, access_ttl_seconds
from identity_service.model.user import OAuthAccount, RefreshToken, RevokedAccessToken, User, utcnow
from identity_service.service.errors import IdentityError
from identity_service.service.tokens import decode, encode_access, encode_refresh, expiry_from_unix

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _drive_connected(db: Session, user_id: int) -> bool:
    account = db.query(OAuthAccount).filter_by(user_id=user_id, provider="google").one_or_none()
    return bool(account is not None and account.refresh_token)


def public_user(db: Session, user: User) -> dict:
    created = _as_utc(user.created_at)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_active": user.is_active,
        "drive_connected": _drive_connected(db, user.id),
        "created_at": created.isoformat(),
    }


def _normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if len(cleaned) > 254 or _EMAIL.fullmatch(cleaned) is None:
        raise IdentityError("Enter a valid email address.")
    return cleaned


def _normalize_name(name: str, email: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        cleaned = email.split("@", 1)[0]
    if len(cleaned) > 120:
        raise IdentityError("Name must be 120 characters or fewer.")
    return cleaned


def prune_revoked_access_tokens(db: Session) -> None:
    deleted = (
        db.query(RevokedAccessToken)
        .filter(RevokedAccessToken.expires_at < utcnow())
        .delete(synchronize_session=False)
    )
    if deleted:
        db.commit()


def issue_tokens(db: Session, user: User) -> dict:
    access, _access_jti, _access_exp = encode_access(user.id, user.email, user.role)
    refresh, refresh_jti, refresh_exp = encode_refresh(user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=refresh_jti,
            token_hash=_digest(refresh),
            expires_at=expiry_from_unix(refresh_exp),
        )
    )
    db.commit()
    db.refresh(user)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": access_ttl_seconds(),
        "user": public_user(db, user),
    }


def create_user(db: Session, email: str, name: str) -> User:
    email = _normalize_email(email)
    name = _normalize_name(name, email)
    role = "admin" if db.query(User).count() == 0 else "viewer"
    user = User(email=email, name=name, role=role, is_active=True)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise IdentityError("An account with this email already exists.", 409) from None
    db.refresh(user)
    return user


def _bearer(header: str | None) -> str:
    if not header:
        raise IdentityError("Authentication required.", 401)
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        raise IdentityError("Authentication required.", 401)
    return value.strip()


def _user_from_access(db: Session, token: str) -> User:
    prune_revoked_access_tokens(db)
    payload = decode(token, "access")
    jti = str(payload.get("jti") or "")
    if db.get(RevokedAccessToken, jti) is not None:
        raise IdentityError("Invalid or expired token.", 401)
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        raise IdentityError("Invalid or expired token.", 401) from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise IdentityError("Invalid or expired token.", 401)
    return user


def authenticate_header(db: Session, authorization: str | None) -> User:
    return _user_from_access(db, _bearer(authorization))


def current_user(db: Session, authorization: str | None) -> dict:
    return public_user(db, authenticate_header(db, authorization))


def refresh(db: Session, refresh_token: str) -> dict:
    payload = decode(refresh_token, "refresh")
    jti = str(payload.get("jti") or "")
    row = db.query(RefreshToken).filter_by(jti=jti).one_or_none()
    if row is None or not hmac.compare_digest(row.token_hash, _digest(refresh_token)):
        raise IdentityError("Invalid or expired refresh token.", 401)
    now = utcnow()
    if row.revoked_at is not None:
        db.query(RefreshToken).filter(
            RefreshToken.user_id == row.user_id,
            RefreshToken.revoked_at.is_(None),
        ).update({RefreshToken.revoked_at: now}, synchronize_session=False)
        db.commit()
        raise IdentityError("Refresh token was already used. Sign in again.", 401)
    if _as_utc(row.expires_at) <= now:
        row.revoked_at = now
        db.commit()
        raise IdentityError("Invalid or expired refresh token.", 401)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise IdentityError("Invalid or expired refresh token.", 401)
    row.revoked_at = now
    db.commit()
    return issue_tokens(db, user)


def logout(db: Session, authorization: str | None, refresh_token: str) -> dict:
    user = authenticate_header(db, authorization)
    payload = decode(_bearer(authorization), "access")
    jti = str(payload.get("jti") or "")
    expires = payload.get("exp")
    if jti and isinstance(expires, int) and db.get(RevokedAccessToken, jti) is None:
        db.add(RevokedAccessToken(jti=jti, expires_at=expiry_from_unix(expires)))
    if refresh_token:
        try:
            refresh_payload = decode(refresh_token, "refresh")
        except IdentityError:
            refresh_payload = None
        if refresh_payload is not None:
            row = db.query(RefreshToken).filter_by(jti=str(refresh_payload.get("jti") or "")).one_or_none()
            if row is not None and row.user_id == user.id and row.revoked_at is None:
                row.revoked_at = utcnow()
    db.commit()
    return {"status": "signed_out"}


def list_users(db: Session, authorization: str | None) -> list[dict]:
    actor = authenticate_header(db, authorization)
    if actor.role != "admin":
        raise IdentityError("Admin role required.", 403)
    rows = db.query(User).order_by(User.id.asc()).all()
    return [public_user(db, row) for row in rows]


def set_role(db: Session, authorization: str | None, user_id: int, role: str) -> dict:
    actor = authenticate_header(db, authorization)
    if actor.role != "admin":
        raise IdentityError("Admin role required.", 403)
    if role not in ROLES:
        raise IdentityError("Role must be admin, researcher, or viewer.")
    target = db.get(User, user_id)
    if target is None:
        raise IdentityError("User not found.", 404)
    if target.id == actor.id and role != "admin":
        raise IdentityError("You cannot remove your own admin role.")
    target.role = role
    db.commit()
    db.refresh(target)
    return public_user(db, target)
