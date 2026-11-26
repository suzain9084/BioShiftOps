"""Signed access tokens, refresh tokens, and short-lived OAuth state."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import jwt

from identity_service.db_utils.config import AUDIENCE, ISSUER, access_ttl_seconds, jwt_secret, refresh_ttl_seconds, state_ttl_seconds
from identity_service.service.errors import IdentityError


def _now() -> int:
    return int(datetime.now(timezone.utc).timestamp())


def encode(claims: dict, ttl_seconds: int) -> tuple[str, str, int]:
    issued = _now()
    expires = issued + ttl_seconds
    jti = uuid.uuid4().hex
    body = dict(claims)
    body.update(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": issued,
            "exp": expires,
            "jti": jti,
        }
    )
    token = jwt.encode(body, jwt_secret(), algorithm="HS256")
    return token, jti, expires


def encode_access(user_id: int, email: str, role: str) -> tuple[str, str, int]:
    return encode(
        {"sub": str(user_id), "email": email, "role": role, "type": "access"},
        access_ttl_seconds(),
    )


def encode_refresh(user_id: int) -> tuple[str, str, int]:
    return encode({"sub": str(user_id), "type": "refresh"}, refresh_ttl_seconds())


def encode_state() -> str:
    token, _jti, _expires = encode({"type": "oauth_state"}, state_ttl_seconds())
    return token


def decode(token: str, expected_type: str) -> dict:
    if not token:
        raise IdentityError("Invalid or expired token.", 401)
    try:
        payload = jwt.decode(
            token,
            jwt_secret(),
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
        )
    except jwt.PyJWTError:
        raise IdentityError("Invalid or expired token.", 401) from None
    if payload.get("type") != expected_type:
        raise IdentityError("Invalid or expired token.", 401)
    return payload


def expiry_from_unix(expires: int) -> datetime:
    return datetime.fromtimestamp(expires, tz=timezone.utc)
