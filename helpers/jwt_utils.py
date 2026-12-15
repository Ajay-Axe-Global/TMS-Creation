"""
Login passwords (one-way hashes) and the session token.

The token travels ONLY in an HttpOnly cookie (COOKIE_NAME): page scripts can never read it, so a script injected into
a page cannot steal it. It carries the user id and the user's session epoch ("ep"); raising User.session_epoch
(password change, password reset, deactivation, role change) makes every token issued before it invalid at once.
"""
import datetime
import os

import jwt
from werkzeug.security import check_password_hash, generate_password_hash

JWT_ALGO = "HS256"
JWT_EXPIRY_HOURS = int(os.getenv("JWT_EXPIRY_HOURS", "12"))

COOKIE_NAME = "tms_session"
# COOKIE_SECURE=1 once the platform is served over HTTPS: the browser then never sends the cookie over plain HTTP.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"


def _secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET is not set in .env")
    return secret


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return check_password_hash(password_hash, password)


def issue_token(user) -> str:
    """The token only identifies the user. Role, active flag and grants are
    re-read from the DB on every request (helpers/decorators.py), so a
    deactivation or grant change takes effect immediately, not at token expiry."""
    now = datetime.datetime.utcnow()
    return jwt.encode(
        {"user_id": user.id, "ep": user.session_epoch or 0,
         "iat": now, "exp": now + datetime.timedelta(hours=JWT_EXPIRY_HOURS)},
        _secret(), algorithm=JWT_ALGO,
    )


def decode_token(token: str) -> dict:
    return jwt.decode(token, _secret(), algorithms=[JWT_ALGO])


def end_other_sessions(user) -> None:
    """Every token issued to this user so far stops working (the caller commits)."""
    user.session_epoch = (user.session_epoch or 0) + 1


def set_session_cookie(resp, token: str):
    # SameSite=Strict: the browser never attaches the cookie to a request started by another site.
    resp.set_cookie(COOKIE_NAME, token, max_age=JWT_EXPIRY_HOURS * 3600, httponly=True,
                    secure=COOKIE_SECURE, samesite="Strict", path="/")
    return resp


def clear_session_cookie(resp):
    resp.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=COOKIE_SECURE, samesite="Strict")
    return resp
