"""
Sync, Preview, Edit (route / all values) and Create.
"""
import datetime

from database import source_sync
from database.db import SessionLocal
from database.models import Shipment
from flask import current_app, g, jsonify, request
from helpers import flows, jobs, manual_edits, order_preview
from helpers.audit import audit
from helpers.decorators import client_access_required

from helpers.client_page.values import _ROUTE_VALUE, _chosen_containers


def register(bp, client_or_404, shipment_or_404):
    """Adds these routes to the customer blueprint (helpers/client_page/blueprint.make_blueprint)."""

    @bp.route("/<client_slug>/sync", methods=["POST"])
    @client_access_required()
    def sync(client_slug):
        """Load THIS client's shipments from the source (the same load as Admin's, limited to one client)."""
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            try:
                result = source_sync.sync(session, client=client)
            except source_sync.SourceBusy as e:
                return jsonify({"error": str(e)}), 409
            except source_sync.SourceError as e:
                # the full reason (it can name hosts / tables) is for the log and Admin, not for every user
                current_app.logger.warning("Sync of %s failed: %s", client.name, e)
                return jsonify({"error": "The source database could not be read — tell an administrator."}), 502
            audit(session, g.user["user_id"], "source_sync", client.name,
                  f'{result["fetched"]} rows; shipments {result["shipments"]}; containers {result["containers"]}')
            session.commit()
            return jsonify({k: result[k] for k in ("fetched", "shipments", "containers", "locked", "warnings",
                                                   "skipped", "missing_containers")})
        finally:
            session.close()

    @bp.route("/<client_slug>/preview", methods=["POST"])
    @client_access_required()
    def preview(client_slug):
        """What Create would type into TMS for the selected shipments — read-only, nothing is queued or saved.
        "containers": {shipment id: [container no. ...]} previews only those (a batch); else every container still
        to create."""
        body = request.get_json(silent=True) or {}
        ids = body.get("shipment_ids")
        chosen = _chosen_containers(body)
        if chosen is False:
            return jsonify({"error": "The chosen containers are not valid."}), 400
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            return jsonify({"error": "Select at least one shipment."}), 400
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            if not flows.available(session, client):
                return jsonify({"error": f"There is no TMS order flow for {client.client_name} yet — "
                                         "ask an administrator to add it."}), 409
            out = []
            for sid in ids[:order_preview.MAX_SHIPMENTS]:
                shipment = session.get(Shipment, sid)
                if shipment is None or shipment.client_id != client.id:
                    continue
                try:
                    out.append(order_preview.preview(session, client, shipment, chosen.get(sid)))
                except Exception as e:                   # noqa: BLE001 — one shipment's problem must not hide the rest
                    current_app.logger.warning("Preview of shipment %s failed: %s", sid, e)
                    out.append({"shipment": shipment.itos_no or shipment.bl_number, "error": str(e).splitlines()[0][:300]})
            session.rollback()                           # read-only: never keep anything a builder may have touched
            return jsonify({"previews": out, "more": max(0, len(ids) - order_preview.MAX_SHIPMENTS)})
        finally:
            session.close()

    @bp.route("/<client_slug>/route", methods=["POST"])
    @client_access_required()
    def set_route(client_slug):
        """Edit: {"shipment_ids": [...], "customer_no", "tradelane_no"} saves them on those shipments (they then win over
        the lane rules); {"shipment_ids": [...], "reset": true} goes back to the rules. "intris_no" (optional, "" clears)
        sets the Intris no. — with or without a route change. Queued / created ones are left."""
        body = request.get_json(silent=True) or {}
        ids = body.get("shipment_ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            return jsonify({"error": "Select at least one shipment."}), 400
        reset = body.get("reset") is True
        customer = str(body.get("customer_no") or "").strip().upper()
        lane = str(body.get("tradelane_no") or "").strip().upper()
        do_route = reset or "customer_no" in body or "tradelane_no" in body
        do_intris = "intris_no" in body
        intris = str(body.get("intris_no") or "").strip()
        if not do_route and not do_intris:
            return jsonify({"error": "Nothing to save."}), 400
        if len(intris) > 120:
            return jsonify({"error": "The Intris no. is longer than 120 characters."}), 400
        if do_route and not reset:
            if not customer and not lane:
                return jsonify({"error": "Give a customer no. and/or a trade lane, or reset to the rule."}), 400
            for label, v in (("Customer no.", customer), ("Trade lane", lane)):
                if v and not _ROUTE_VALUE.match(v):
                    return jsonify({"error": f"{label} '{v[:60]}' is not valid (letters, digits, - . / _ ; max 60)."}), 400
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            changed, locked = [], []
            for sid in dict.fromkeys(ids):
                s = session.get(Shipment, sid)
                if s is None or s.client_id != client.id:
                    continue
                if s.tms_status not in jobs.QUEUEABLE:
                    locked.append(s.itos_no or s.bl_number)
                    continue
                if do_route:
                    s.route_customer_no = None if reset else (customer or None)
                    s.route_tradelane_no = None if reset else (lane or None)
                    s.route_set_by = None if reset else g.user.get("username")
                    s.route_set_at = None if reset else datetime.datetime.utcnow()
                if do_intris:
                    s.intris_no = intris or None
                changed.append(s.itos_no or s.bl_number)
            if changed:
                which = ", ".join(map(str, changed[:20]))
                if do_route:
                    audit(session, g.user["user_id"], "route_reset" if reset else "route_set", client.name,
                          ("back to the rule" if reset else f"customer {customer or '(rule)'}, lane {lane or '(rule)'}")
                          + f" — {len(changed)} shipment(s): {which}")
                if do_intris:
                    audit(session, g.user["user_id"], "intris_set", client.name,
                          f"Intris no. {intris or '(cleared)'} — {len(changed)} shipment(s): {which}")
            session.commit()
            return jsonify({"changed": len(changed), "locked": locked})
        finally:
            session.close()

    # ── "Edit all": a user types the values the source does not have yet (helpers/manual_edits.py) ─────────────

    @bp.route("/<client_slug>/shipments/<int:shipment_id>/edit", methods=["GET"])
    @client_access_required()
    def edit_form(client_slug, shipment_id):
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            shipment = shipment_or_404(session, client, shipment_id)
            return jsonify({"shipment": shipment.itos_no or shipment.bl_number,
                            "editable": shipment.tms_status in jobs.QUEUEABLE and bool(jobs.remaining(shipment)),
                            **manual_edits.form(shipment)})
        finally:
            session.close()

    @bp.route("/<client_slug>/shipments/<int:shipment_id>/edit", methods=["POST"])
    @client_access_required()
    def edit_save(client_slug, shipment_id):
        """{"shipment": {column: text}, "containers": {container no.: {column: text}}} (only what changed), or
        {"reset": true} = back to the source's values."""
        body = request.get_json(silent=True) or {}
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            shipment = shipment_or_404(session, client, shipment_id)
            # locked until saved: a Create of this shipment at the same moment waits, so it queues the saved values
            session.refresh(shipment, with_for_update=True)
            if shipment.tms_status not in jobs.QUEUEABLE or not jobs.remaining(shipment):
                return jsonify({"error": "This shipment is queued, running or fully created — it can no longer be edited."}), 409
            who = g.user.get("username") or str(g.user["user_id"])
            if body.get("reset") is True:
                manual_edits.freeze_created(shipment, list(shipment.edits or {}))   # created containers keep theirs
                back = manual_edits.reset(shipment)
                for c in shipment.containers:
                    if not c.tms_order_no:
                        back += [f"{c.container_no} {col}" for col in manual_edits.reset(c)]
                if back:
                    audit(session, g.user["user_id"], "edit_reset", client.name,
                          f"{shipment.itos_no or shipment.bl_number}: back to the source — {', '.join(back)[:400]}")
                session.commit()
                return jsonify({"changed": len(back), "problems": jobs.build_payload(session, client, shipment)[1]})
            try:
                changed = manual_edits.apply(shipment, body, who)
            except manual_edits.EditRejected as e:
                session.rollback()
                return jsonify({"error": str(e)}), 400
            if changed:
                audit(session, g.user["user_id"], "edit_values", client.name,
                      f"{shipment.itos_no or shipment.bl_number}: {', '.join(changed)[:400]}")
            session.commit()
            # what would still stop a Create (unknown depot, carrier ...): shown to the user straight away
            session.refresh(shipment)
            return jsonify({"changed": len(changed), "problems": jobs.build_payload(session, client, shipment)[1]})
        finally:
            session.close()

    @bp.route("/<client_slug>/create", methods=["POST"])
    @client_access_required()
    def create(client_slug):
        body = request.get_json(silent=True) or {}
        ids = body.get("shipment_ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            return jsonify({"error": "Select at least one shipment."}), 400
        chosen = _chosen_containers(body)
        if chosen is False:
            return jsonify({"error": "The chosen containers are not valid."}), 400
        if any(not nos for nos in chosen.values()):
            return jsonify({"error": "Choose at least one container to create."}), 400
        session = SessionLocal()
        try:
            client = client_or_404(session, client_slug)
            if not flows.available(session, client):
                return jsonify({"error": f"There is no TMS order flow for {client.client_name} yet — "
                                         "ask an administrator to add it."}), 409
            try:
                return jsonify(jobs.enqueue(session, g.user["user_id"], client, ids, chosen or None))
            except jobs.JobError as e:
                session.rollback()
                return jsonify({"error": str(e)}), 400
        finally:
            session.close()
