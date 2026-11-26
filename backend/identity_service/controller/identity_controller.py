from urllib.parse import quote, urlencode

from flask import jsonify, make_response, redirect, request

from identity_service.service.identity_service import AuthError, IdentityService
from identity_service.service.oauth import OAuthError
from identity_service.view.indentity_view import IdentityView


def _browser_return(url: str, params: dict):
    return redirect(f"{url}#{urlencode(params, quote_via=quote)}")


def _bearer() -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError("Authentication required", 401)
    return token.strip()


class IdentityController:
    def __init__(self):
        self.service = IdentityService()

    def health(self):
        return jsonify({"status": "ok"})

    def start_google(self):
        url = self.service.begin_google_oauth(request.args.get("return_to"))
        return jsonify(IdentityView.authorization(url))

    def google_callback(self):
        code = (request.args.get("code") or "").strip()
        state = (request.args.get("state") or "").strip()
        try:
            body, return_to = self.service.complete_google_oauth(
                code=code,
                state=state,
                error=request.args.get("error"),
            )
        except (AuthError, OAuthError) as exc:
            target = getattr(exc, "return_to", None)
            if target:
                return _browser_return(target, {"error": exc.message})
            raise
        if return_to:
            return _browser_return(
                return_to,
                {"access_token": body["access_token"], "refresh_token": body["refresh_token"]},
            )
        return jsonify(body)

    def me(self):
        user = self.service.authenticate(_bearer())
        return jsonify(self.service.public_user(user))

    def verify(self):
        user = self.service.authenticate(_bearer())
        response = make_response(jsonify({"id": user.id, "email": user.email}))
        response.headers["X-User-Id"] = str(user.id)
        response.headers["X-User-Email"] = user.email
        return response

    def refresh(self):
        payload = request.get_json(silent=True) or {}
        token = payload.get("refresh_token") if isinstance(payload, dict) else ""
        return jsonify(self.service.refresh(token or ""))

    def logout(self):
        payload = request.get_json(silent=True) or {}
        token = payload.get("refresh_token") if isinstance(payload, dict) else ""
        self.service.logout(_bearer(), token or "")
        return jsonify({"status": "ok"})

    def drive_token(self):
        user = self.service.authenticate(_bearer())
        from identity_service.service.oauth import refresh_google_access
        from shared.utils.db_utils import db

        return jsonify(refresh_google_access(db.session, user.id))


identity_controller = IdentityController()
