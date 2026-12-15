"""
Documents (upload / download / remove) and run videos.
"""
import re

from database.db import SessionLocal
from database.models import JobVideo
from flask import abort, g, jsonify, request, send_file
from helpers import job_video, shipment_files
from helpers.decorators import client_access_required


def register(bp, client_or_404, shipment_or_404, editable_or_409):
    """Adds these routes to the customer blueprint (helpers/client_page/blueprint.make_blueprint)."""

    # ── the documents attached to a shipment (classified by the box they were dropped in) ──────────

    @bp.route("/<client_slug>/shipments/<int:shipment_id>/files", methods=["POST"])
    @client_access_required()
    def upload_file(client_slug, shipment_id):
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            shipment = shipment_or_404(session, client, shipment_id)
            locked = editable_or_409(shipment)
            if locked:
                return locked
            upload = request.files.get("file")
            if upload is None:
                return jsonify({"error": "No file received."}), 400
            try:
                # "containers": the container numbers this document belongs to ("Separate"); empty = All
                nos = [n for n in re.split(r"[,\s]+", request.form.get("containers", "")) if n][:200]
                sf = shipment_files.save_upload(session, shipment, upload, g.user["user_id"],
                                                request.form.get("doc_type", ""), nos or None)
            except shipment_files.FileRejected as e:
                session.rollback()
                return jsonify({"error": str(e)}), 400
            return jsonify({"id": sf.id, "doc_type": sf.doc_type, "name": sf.original_name, "size": sf.size,
                            "containers": sf.container_nos or []})
        finally:
            session.close()

    @bp.route("/<client_slug>/shipments/<int:shipment_id>/files/<int:file_id>", methods=["GET"])
    @client_access_required()
    def download_file(client_slug, shipment_id, file_id):
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            shipment = shipment_or_404(session, client, shipment_id)
            sf = shipment_files.get(shipment, file_id)
            if sf is None or not shipment_files.exists(sf):
                abort(404)
            # as_attachment: an uploaded document is never rendered inline on our own origin.
            return send_file(shipment_files.absolute_path(sf), as_attachment=True, download_name=sf.original_name)
        finally:
            session.close()

    @bp.route("/<client_slug>/shipments/<int:shipment_id>/files/<int:file_id>", methods=["DELETE"])
    @client_access_required()
    def delete_file(client_slug, shipment_id, file_id):
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            shipment = shipment_or_404(session, client, shipment_id)
            locked = editable_or_409(shipment)
            if locked:
                return locked
            return jsonify({"removed": shipment_files.remove(session, shipment, file_id)})
        finally:
            session.close()

    # ── the recording of a run (helpers/job_video.py) ─────────────────────────────────────────────

    @bp.route("/<client_slug>/shipments/<int:shipment_id>/videos/<int:video_id>", methods=["GET"])
    @client_access_required()
    def watch_video(client_slug, shipment_id, video_id):
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            shipment = shipment_or_404(session, client, shipment_id)
            v = session.get(JobVideo, video_id)
            if v is None or v.status != "ready" or v.job.shipment_id != shipment.id or not job_video.exists(v):
                abort(404)
            # conditional: the browser can seek (Range requests) instead of downloading everything first
            return send_file(job_video.absolute_path(v), mimetype="video/webm", conditional=True)
        finally:
            session.close()
