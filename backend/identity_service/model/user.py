from datetime import datetime, timezone

from sqlalchemy.orm import relationship

from shared.utils.db_utils import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False, default="")
    google_sub = db.Column(db.String(255), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    oauth_account = relationship("OAuthAccount", back_populates="user", uselist=False)


class OAuthAccount(db.Model):
    """Google account linked to a user. The refresh token is how Drive is accessed."""

    __tablename__ = "oauth_accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    provider = db.Column(db.String(32), nullable=False, default="google")
    refresh_token = db.Column(db.Text, nullable=True)

    user = relationship("User", back_populates="oauth_account")


class AuthFamily(db.Model):
    """One sign-in. Refresh rotation stays inside the family; reuse revokes it."""

    __tablename__ = "auth_families"

    id = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    revoked = db.Column(db.Boolean, nullable=False, default=False)


class RefreshToken(db.Model):
    __tablename__ = "refresh_tokens"

    id = db.Column(db.Integer, primary_key=True)
    family_id = db.Column(db.String(36), db.ForeignKey("auth_families.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    revoked = db.Column(db.Boolean, nullable=False, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)

    family = relationship("AuthFamily")


class OAuthState(db.Model):
    __tablename__ = "oauth_states"

    state = db.Column(db.String(128), primary_key=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    return_to = db.Column(db.String(500), nullable=True)
