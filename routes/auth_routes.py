import os
import threading
import time

from flask import Blueprint, g, jsonify, request

from database.db import SessionLocal
from database.models import User
from helpers import audit as audit_svc
from helpers.decorators import csrf_ok, login_required
from helpers.convert import slugify
from helpers.jwt_utils import (clear_session_cookie, end_other_sessions, hash_password, issue_token,
                               set_session_cookie, verify_password)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

MIN_PASSWORD_LEN = 8


# ── failed-login lockout ─────────────────────────────────────────────────────────────────────────────────────────────
# LOGIN_MAX_FAILURES wrong passwords for one username from one address within LOGIN_LOCK_MINUTES lock that pair for the
# rest of the window. Kept in memory: one server process, and a restart only clears the count.

def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


MAX_FAILURES = _int_env("LOGIN_MAX_FAILURES", 5)
LOCK_SECONDS = _int_env("LOGIN_LOCK_MINUTES", 15) * 60

_failures: dict[tuple[str, str], list[float]] = {}
_failures_lock = threading.Lock()


def _key(username: str) -> tuple[str, str]:
    return request.remote_addr or "?", username.lower()


def _recent(key, now) -> list[float]:
    """The failures of `key` still inside the window (older ones dropped). Call with _failures_lock held."""
    times = [t for t in _failures.get(key, []) if now - t < LOCK_SECONDS]
    if times:
        _failures[key] = times
    else:
        _failures.pop(key, None)
    return times


def _locked_for(key) -> int:
    """Seconds until `key` may try again (0 = not locked)."""
    now = time.monotonic()
    with _failures_lock:
        times = _recent(key, now)
        return int(LOCK_SECONDS - (now - times[0])) + 1 if len(times) >= MAX_FAILURES else 0


def _record_failure(key) -> None:
    now = time.monotonic()
    with _failures_lock:
        _failures[key] = _recent(key, now) + [now]


def _clear_failures(key) -> None:
    with _failures_lock:
        _failures.pop(key, None)


# ── routes ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _profile(session, user: User) -> dict:
    cred = user.tms_credential
    return {
        "id": user.id, "name": user.name, "username": user.username, "role": user.role,
        "tms_status": cred.status if cred else "not_set",
        # flow_slug = the customer's code folder, which is also the URL prefix: /app/<flow_slug>/<client_slug>/
        "grants": [{"client_id": gr.client_id, "client_slug": gr.client.slug, "client_name": gr.client.name,
                    "flow_slug": slugify(gr.client.client_name)}
                   for gr in user.grants if gr.client.is_active],
    }


@bp.route("/login", methods=["POST"])
def login():
    if not csrf_ok():
        return jsonify({"error": "Request refused (missing security header)"}), 403
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return jsonify({"error": "username and password are required"}), 400

    key = _key(username)
    wait = _locked_for(key)
    if wait:
        minutes = (wait + 59) // 60
        return jsonify({"error": f"Too many failed attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}."}), 429

    session = SessionLocal()
    try:
        user = session.query(User).filter_by(username=username).first()
        if not user or not verify_password(password, user.password_hash):
            _record_failure(key)
            return jsonify({"error": "Invalid username or password"}), 401
        _clear_failures(key)
        if not user.is_active:
            return jsonify({"error": "This account has been deactivated"}), 403
        profile = _profile(session, user)
        if user.role != "admin" and not profile["grants"]:
            return jsonify({"error": "This account has no client assigned. Contact an admin."}), 403
        # The token goes into the HttpOnly cookie only, never into the response body.
        return set_session_cookie(jsonify(profile), issue_token(user))
    finally:
        session.close()


@bp.route("/logout", methods=["POST"])
def logout():
    # Ends this browser's session. No sign-in needed: clearing a cookie is harmless.
    return clear_session_cookie(jsonify({"ok": True}))


@bp.route("/me")
@login_required
def me():
    session = SessionLocal()
    try:
        return jsonify(_profile(session, session.get(User, g.user["user_id"])))
    finally:
        session.close()


@bp.route("/change-password", methods=["POST"])
@login_required
def change_password():
    data = request.get_json(silent=True) or {}
    new = data.get("new_password") or ""
    if len(new) < MIN_PASSWORD_LEN:
        return jsonify({"error": f"Password must be at least {MIN_PASSWORD_LEN} characters"}), 400
    session = SessionLocal()
    try:
        user = session.get(User, g.user["user_id"])
        if not verify_password(data.get("current_password") or "", user.password_hash):
            return jsonify({"error": "Current password is incorrect"}), 403
        user.password_hash = hash_password(new)
        end_other_sessions(user)        # every other browser signed in as this user is signed out
        audit_svc.audit(session, user.id, "user.change_password", user.username)
        session.commit()
        # ...but this one stays signed in, with a token for the new epoch.
        return set_session_cookie(jsonify({"ok": True}), issue_token(user))
    finally:
        session.close()
