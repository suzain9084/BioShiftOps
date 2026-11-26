from flask import Blueprint

from identity_service.controller.identity_controller import identity_controller

identity_routes = Blueprint("identity_routes", __name__)


@identity_routes.get("/api/auth/health")
def health():
    return identity_controller.health()


@identity_routes.get("/api/auth/oauth/google")
def google_start():
    return identity_controller.start_google()


@identity_routes.get("/api/auth/oauth/google/callback")
def google_callback():
    return identity_controller.google_callback()


@identity_routes.get("/api/auth/me")
def me():
    return identity_controller.me()


@identity_routes.get("/api/auth/verify")
def verify():
    return identity_controller.verify()


@identity_routes.post("/api/auth/refresh")
def refresh():
    return identity_controller.refresh()


@identity_routes.post("/api/auth/logout")
def logout():
    return identity_controller.logout()


@identity_routes.get("/api/auth/drive-token")
def drive_token():
    return identity_controller.drive_token()
