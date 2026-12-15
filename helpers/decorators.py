from functools import wraps

import jwt as pyjwt
from flask import g, jsonify, request

from database.db import SessionLocal
from database.models import User
from helpers.jwt_utils import COOKIE_NAME, decode_token

# Every request that changes something must carry this header. A form or link on another site cannot add a custom
# header, so together with the SameSite=Strict cookie it stops cross-site request forgery. auth/client.js adds it.
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "tms"
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def csrf_ok() -> bool:
    return request.method in _SAFE_METHODS or request.headers.get(CSRF_HEADER) == CSRF_VALUE


def current_identity():
    """The signed-in user from the session cookie, or None. Validates the token, then loads the user from the DB so
    role / is_active / grants are always current, and refuses a token from before the user's last session reset."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None, "Not signed in"
    try:
        payload = decode_token(token)
    except pyjwt.ExpiredSignatureError:
        return None, "Session expired"
    except pyjwt.InvalidTokenError:
        return None, "Invalid session"

    session = SessionLocal()
    try:
        user = session.get(User, payload.get("user_id"))
        if not user or not user.is_active:
            return None, "Account not found or deactivated"
        if payload.get("ep", 0) != (user.session_epoch or 0):
            return None, "Session ended. Please sign in again."
        return {
            "user_id": user.id,
            "username": user.username,
            "name": user.name,
            "role": user.role,
            "grants": [{"client_id": gr.client_id, "client_slug": gr.client.slug}
                       for gr in user.grants if gr.client.is_active],
        }, None
    finally:
        session.close()


def can_open_client(identity: dict, slug: str) -> bool:
    return identity["role"] == "admin" or any(gr["client_slug"] == slug for gr in identity["grants"])


def _authenticate():
    """(identity dict, None) or (None, error response)."""
    if not csrf_ok():
        return None, (jsonify({"error": "Request refused (missing security header)"}), 403)
    identity, why = current_identity()
    if identity is None:
        return None, (jsonify({"error": why}), 401)
    return identity, None


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        identity, err = _authenticate()
        if err:
            return err
        g.user = identity
        return f(*args, **kwargs)
    return wrapper


def role_required(role):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            identity, err = _authenticate()
            if err:
                return err
            if identity["role"] != role:
                return jsonify({"error": "Forbidden"}), 403
            g.user = identity
            return f(*args, **kwargs)
        return wrapper
    return decorator


def client_access_required(client_slug: str | None = None):
    """Admins reach every client; a user only the clients granted to them. Put this on
    every route a client's flow exposes. One flow serves all of a customer's warehouses
    (emvia_1147, emvia_nnrc), so with no argument the client is read from the route's
    <client_slug> URL parameter."""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            identity, err = _authenticate()
            if err:
                return err
            if not can_open_client(identity, client_slug or kwargs.get("client_slug")):
                return jsonify({"error": "Forbidden — you do not have access to this client"}), 403
            g.user = identity
            return f(*args, **kwargs)
        return wrapper
    return decorator
