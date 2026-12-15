"""
/api/admin/dashboard: who created which orders (admin/dashboard.py counts).
"""
from functools import wraps

from admin import dashboard
from database.db import SessionLocal
from flask import jsonify, request
from helpers.decorators import role_required

from routes.admin._shared import bp


# Dashboard — who created which orders (see admin/dashboard.py for what is counted)
def _period():
    return dashboard.resolve_period(request.args.get("period"), request.args.get("since"),
                                    request.args.get("until"), request.args.get("tz"))


def _dash(fn):
    """Like api(), but dashboard errors (bad period) become a JSON 400."""
    @wraps(fn)
    @role_required("admin")
    def wrapper(**kwargs):
        session = SessionLocal()
        try:
            return jsonify(fn(session, **kwargs))
        except dashboard.DashboardError as e:
            return jsonify({"error": e.message}), e.status
        finally:
            session.close()
    return wrapper


def _filters():
    return {"user_id": request.args.get("user_id", type=int), "client_id": request.args.get("client_id", type=int)}


@bp.route("/stats", methods=["GET"])
@_dash
def dash_stats(session):
    return dashboard.stats(session, client_id=request.args.get("client_id", type=int), tz_name=request.args.get("tz"))


@bp.route("/stats/by-client", methods=["GET"])
@_dash
def dash_by_client(session):
    return dashboard.by_client(session, *_period())


@bp.route("/jobs/summary", methods=["GET"])
@_dash
def dash_summary(session):
    return dashboard.summary(session, *_period(), search=request.args.get("search") or None, **_filters())


@bp.route("/jobs/productivity", methods=["GET"])
@_dash
def dash_productivity(session):
    return dashboard.productivity(session, *_period(), search=request.args.get("search") or None, **_filters())


@bp.route("/jobs", methods=["GET"])
@_dash
def dash_jobs(session):
    since = until = None
    if request.args.get("period"):
        since, until = _period()
    return dashboard.job_list(session, since=since, until=until, limit=request.args.get("limit", 200, type=int),
                              **_filters())
