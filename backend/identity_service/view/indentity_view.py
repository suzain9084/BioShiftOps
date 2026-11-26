class IdentityView:
    @staticmethod
    def authorization(url: str) -> dict:
        return {"authorization_url": url}

    @staticmethod
    def user(user, drive_connected: bool) -> dict:
        return {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "drive_connected": drive_connected,
        }

    @staticmethod
    def session(user, drive_connected: bool, access_token: str, refresh_token: str) -> dict:
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user": IdentityView.user(user, drive_connected),
        }
