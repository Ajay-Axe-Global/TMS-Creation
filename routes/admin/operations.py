"""
/api/admin source sync, audit trail, run videos.
"""
from admin import service
from database import source_sync
from database.db import SessionLocal
from database.models import JobVideo
from flask import abort, request, send_file
from helpers import job_video
from helpers.audit import audit
from helpers.decorators import role_required

from routes.admin._shared import api, bp


# Shipment source sync (database/source_sync.py): POST ?dry_run=1 previews, GET returns the last result
@bp.route("/sync", methods=["POST"])
@api
def sync_run(session, actor):
    dry = request.args.get("dry_run") == "1"
    try:
        result = source_sync.sync(session, dry_run=dry)
    except source_sync.SourceError as e:
        raise service.ServiceError(str(e), 502)
    if not dry:
        audit(session, actor, "source_sync", None,
              f'{result["fetched"]} rows; shipments {result["shipments"]}; containers {result["containers"]}')
        session.commit()
    return result


@bp.route("/sync", methods=["GET"])
@api
def sync_last(session, actor):
    return source_sync.last_result or {}


# Audit
@bp.route("/audit", methods=["GET"])
@api
def audit_list(session, actor):
    return service.list_audit(session)


# Job videos (helpers/job_video.py): list, watch, delete one, delete the expired ones now
@bp.route("/videos", methods=["GET"])
@api
def videos_list(session, actor):
    return job_video.admin_list(session)


@bp.route("/videos/<int:video_id>/file", methods=["GET"])
@role_required("admin")
def videos_file(video_id):
    session = SessionLocal()
    try:
        v = session.get(JobVideo, video_id)
        if v is None or v.status != "ready" or not job_video.exists(v):
            abort(404)
        return send_file(job_video.absolute_path(v), mimetype="video/webm", conditional=True)
    finally:
        session.close()


@bp.route("/videos/<int:video_id>", methods=["DELETE"])
@api
def videos_delete(session, actor, video_id):
    v = session.get(JobVideo, video_id)
    if v is None:
        raise service.ServiceError("That video no longer exists.", 404)
    target = f"video {v.id} (job {v.job_id})"
    if not job_video.remove(session, v):
        raise service.ServiceError("The file is in use right now — try again in a moment.", 409)
    audit(session, actor, "video_delete", target, None)
    session.commit()
    return {"deleted": 1}


@bp.route("/videos/expired", methods=["DELETE"])
@api
def videos_delete_expired(session, actor):
    n = job_video.cleanup(session)
    audit(session, actor, "video_cleanup", None, f"{n} expired video(s) deleted")
    session.commit()
    return {"deleted": n}
