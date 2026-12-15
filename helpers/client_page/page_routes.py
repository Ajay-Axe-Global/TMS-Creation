"""
The page itself and its /data (shipments, status, files).
"""
from database.db import SessionLocal
from database.models import JobVideo, Shipment, TmsCredential, TmsJob
from flask import g, jsonify, redirect, render_template, request
from helpers import carriers as carrier_svc, flows, job_video, jobs, manual_edits, shipment_files, tms_worker
from helpers.convert import iso as _d, json_number as _n
from helpers.decorators import can_open_client, client_access_required, current_identity
from sqlalchemy import extract
from sqlalchemy.orm import selectinload

from helpers.client_page.values import _container_values, _shown_filter, lane_choices, route_view


def register(bp, client_or_404):
    """Adds these routes to the customer blueprint (helpers/client_page/blueprint.make_blueprint)."""

    @bp.route("/<client_slug>/")
    def index(client_slug):
        # The page shell holds no data (it fetches /data, which enforces access again), but it is only served to a
        # signed-in user who may open this client: anyone else is sent to the sign-in page or their own home.
        identity, _ = current_identity()
        if identity is None:
            return redirect("/login")
        if not can_open_client(identity, client_slug):
            return redirect("/admin" if identity["role"] == "admin" else "/dashboard")
        session = SessionLocal()
        try:
            client_or_404(session, client_slug)
        finally:
            session.close()
        return render_template("client_page/index.html")

    @bp.route("/<client_slug>/data")
    @client_access_required()
    def data(client_slug):
        """Only what the page shows: ?month=2026-11 (one ATA month, the default is the current one) or month=all;
        ?q=text searches every month instead. The page's 2.5 s refresh while a job runs asks for the same."""
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            q = (request.args.get("q") or "").strip()[:100]
            month = (request.args.get("month") or "").strip()
            query = (session.query(Shipment).filter(Shipment.client_id == client.id)
                     .options(selectinload(Shipment.containers), selectinload(Shipment.files), selectinload(Shipment.jobs)))
            where = _shown_filter(month, q)
            if where is not None:
                query = query.filter(where)
            shipments = query.order_by(Shipment.depot_out_from.is_(None), Shipment.depot_out_from, Shipment.itos_no).all()
            ids = [s.id for s in shipments]
            # Latest job per shipment + its latest progress line ("Calling your phone ...").
            latest_job = {s.id: max(s.jobs, key=lambda j: j.id) for s in shipments if s.jobs}
            me_id = g.user["user_id"]
            # Jobs of this client still in flight, in ANY month: the page keeps refreshing while there are any, and
            # the phone-call banner must show even when the user is looking at another month.
            active = (session.query(TmsJob.id, TmsJob.user_id)
                      .filter(TmsJob.client_id == client.id, TmsJob.status.in_(jobs.ACTIVE)).all())
            events = jobs.latest_events(session, [j.id for j in active])
            my_calls = [events[j.id][0] for j in active if j.user_id == me_id and j.id in events]
            code_of = carrier_svc.matcher(session)
            cred = session.query(TmsCredential).filter_by(user_id=me_id).first()
            # The finished recordings of the shown shipments' runs (one query, not one per row).
            videos: dict[int, list] = {}
            if ids:
                for v, shipment_id in (session.query(JobVideo, TmsJob.shipment_id).join(TmsJob, JobVideo.job_id == TmsJob.id)
                                       .filter(TmsJob.shipment_id.in_(ids), JobVideo.status == "ready")
                                       .order_by(JobVideo.id).all()):
                    if job_video.exists(v):
                        videos.setdefault(shipment_id, []).append(job_video.view(v))
            # the years that have shipments, for the year list (cheap: one DISTINCT)
            years = sorted({int(y) for (y,) in session.query(extract("year", Shipment.depot_out_from))
                            .filter(Shipment.client_id == client.id, Shipment.depot_out_from.isnot(None)).distinct()})

            def activity(s):
                job = latest_job.get(s.id)
                if job is None or job.status not in jobs.ACTIVE:
                    return None
                kind, message = events.get(job.id, ("", ""))
                return {"kind": kind, "message": message, "mine": job.user_id == me_id}

            return jsonify({
                "client": {"name": client.name, "client_name": client.client_name, "warehouse": client.warehouse},
                "me": {"tms_login": cred is not None, "tms_status": cred.status if cred else "not_set"},
                # False = dry run: jobs sign in and reach the Orders list but create nothing.
                "create_enabled": tms_worker.create_enabled(),
                # False = no clients/<customer>/ file yet: the data shows, but nothing can be created
                "flow_ready": flows.available(session, client),
                "doc_types": [{"id": t, "label": label} for t, label in shipment_files.DOC_TYPES],
                "lane_choices": lane_choices(client),          # what Edit offers (plus "type another")
                "years": years,
                "active_jobs": len(active),          # in any month: keep refreshing while > 0
                "my_calls": my_calls,                # this user's in-flight jobs' latest kind ("calling" ...), any month
                "shipments": [{
                    "id": s.id,
                    "itos_no": s.itos_no,
                    "intris_no": s.intris_no,
                    "product": s.product,
                    "client_ref": s.client_ref,
                    "tms_customer_ref": s.tms_customer_ref,
                    "forwarder": s.forwarder,
                    "carrier": s.carrier,
                    **route_view(client, s, code_of),
                    "remarks": s.remarks,
                    "vessel_name": s.vessel_name,
                    "ata_date": _d(s.depot_out_from),     # the source's ata_date is stored as depot_out_from
                    "bl_number": s.bl_number,
                    # every File No. of the BL (one per batch), else what the latest run left
                    "tms_file_no": ", ".join(dict.fromkeys(c.tms_file_no for c in s.containers if c.tms_file_no))
                                   or s.tms_file_no,
                    "tms_first_order_no": s.tms_first_order_no,
                    "tms_status": s.tms_status,
                    "tms_error": s.tms_error,
                    "created_count": sum(1 for c in s.containers if c.tms_order_no),
                    "edited": manual_edits.marks(s),
                    "selectable": s.tms_status in jobs.QUEUEABLE and bool(jobs.remaining(s)),
                    "activity": activity(s),
                    "videos": videos.get(s.id, []),
                    "files": [{"id": f.id, "doc_type": f.doc_type, "name": f.original_name, "size": f.size,
                               "containers": f.container_nos or [],       # [] = All
                               "missing": not shipment_files.exists(f)} for f in s.files],
                    "depot_in": s.depot_in_address,
                    "depot_in_reference": s.depot_in_reference,
                    "depot_in_date": _d(s.depot_in_date),
                    "depot_out": s.depot_out_address,
                    "depot_out_reference": s.depot_out_reference,
                    "depot_out_date": _d(s.depot_out_date),
                    "depot_out_from": _d(s.depot_out_from),
                    "vgm_closing_date": _d(s.vgm_closing_date),
                    "containers": [{
                        "id": c.id,
                        "container_no": c.container_no,
                        "container_type": c.container_type,
                        "seal_no": c.seal_no,
                        "goods": c.goods,
                        "qty": _n(c.qty),
                        "gross_weight": _n(c.gross_weight),
                        "depot_out": c.depot_out_address or s.depot_out_address,
                        "depot_out_own": bool(c.depot_out_address),
                        "depot_in": c.depot_in_address or s.depot_in_address,
                        "depot_in_own": bool(c.depot_in_address),
                        "depot_in_reference": c.depot_in_reference or s.depot_in_reference,
                        "depot_in_reference_own": bool(c.depot_in_reference),
                        "tms_order_no": c.tms_order_no,
                        "tms_file_no": c.tms_file_no,
                        "itos_no": c.itos_no or s.itos_no,       # its own ITOS, else the shipment's
                        "edited": manual_edits.marks(c),
                        **_container_values(c, s),
                    } for c in s.containers],
                } for s in shipments],
            })
        finally:
            session.close()
