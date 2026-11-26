"""Errors returned to API clients as a JSON detail message."""


class DatasetError(Exception):
    def __init__(self, message: str, status_code: int = 400, issues: list | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.issues = issues or []

    def __str__(self) -> str:
        return self.message
