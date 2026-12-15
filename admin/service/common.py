"""
Shared by every admin service: ServiceError and the input checks.
"""


MIN_PASSWORD_LEN = 8
ROLES = ("admin", "user")


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _clean(value) -> str:
    return (value or "").strip()


def _need(value, label: str) -> str:
    value = _clean(value)
    if not value:
        raise ServiceError(f"{label} is required")
    return value


def _check_password(password: str) -> str:
    if not password or len(password) < MIN_PASSWORD_LEN:
        raise ServiceError(f"Password must be at least {MIN_PASSWORD_LEN} characters")
    return password


def _fmt(dt):
    return dt.isoformat() + "Z" if dt else None
