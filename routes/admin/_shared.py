"""
The /api/admin blueprint and the api() wrapper every admin route uses (admin only, DB session, errors).
"""
from functools import wraps

from admin import service
from database.db import SessionLocal
from flask import Blueprint, g, jsonify, request
from helpers.decorators import role_required


bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


def api(fn):
    """Admin-only, opens/closes the DB session, and turns ServiceError into a JSON error.
    The wrapped function receives (session, actor_id, **url_params)."""
    @wraps(fn)
    @role_required("admin")
    def wrapper(**kwargs):
        session = SessionLocal()
        try:
            return jsonify(fn(session, g.user["user_id"], **kwargs))
        except service.ServiceError as e:
            session.rollback()
            return jsonify({"error": e.message}), e.status
        finally:
            session.close()
    return wrapper


def body():
    return request.get_json(silent=True) or {}
