"""Auth routes. Sign-in is Google only. The gateway leaves that redirect public."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from identity_service.controller import auth_controller
from identity_service.db_utils.database import get_session
from identity_service.model.schemas import LogoutRequest, RefreshRequest, RoleUpdate, TokenResponse, UserResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/health")
def health():
    return {"status": "ok", "name": "identity"}


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_session)):
    return auth_controller.refresh(db, payload)


@router.post("/logout")
def logout(request: Request, payload: LogoutRequest | None = None, db: Session = Depends(get_session)):
    return auth_controller.logout(db, request, payload or LogoutRequest())


@router.get("/me", response_model=UserResponse)
def me(request: Request, db: Session = Depends(get_session)):
    return auth_controller.me(db, request)


@router.get("/verify")
def verify(request: Request, db: Session = Depends(get_session)):
    return auth_controller.verify(db, request)


@router.get("/users", response_model=list[UserResponse])
def users(request: Request, db: Session = Depends(get_session)):
    return auth_controller.list_users(db, request)


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def role(user_id: int, payload: RoleUpdate, request: Request, db: Session = Depends(get_session)):
    return auth_controller.set_role(db, request, user_id, payload)


@router.get("/oauth/google")
def google_start():
    return auth_controller.google_start()


@router.get("/oauth/google/callback")
def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_session),
):
    return auth_controller.google_callback(db, code, state, error)
