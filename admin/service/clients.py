"""
Admin > Clients: customer + warehouse, trade lanes, source lookups, deleting / restoring a client.
"""
import datetime

from database.models import Client, ClientMapping, ClientMappingRow, ClientTradeLane, Shipment, ShipmentContainer, SourceLookup, TmsJob, UserClientAccess
from helpers import audit as audit_svc, flows, tradelanes
from helpers.convert import slugify
from sqlalchemy import func
from sqlalchemy.orm import object_session

from admin.service.common import ServiceError, _clean, _need


# ── Clients (one customer at one warehouse) ───────────────────────────────────

def list_lookups(session):
    """Customer and warehouse names as the source spells them — suggestions for the Add client form."""
    out = {"clients": [], "warehouses": [], "carriers": tradelanes.choices(session),
           # the container types the shipments have — suggestions for a trade lane's container type
           # ("40 HC" and "40HC" are one type for the lanes: offered once)
           "container_types": list({tradelanes.type_key(t): t.strip().upper() for (t,) in
                                    session.query(ShipmentContainer.container_type)
                                    .filter(ShipmentContainer.container_type.isnot(None))
                                    .distinct().order_by(ShipmentContainer.container_type).all()
                                    if tradelanes.type_key(t)}.values())}
    for r in session.query(SourceLookup).order_by(func.lower(SourceLookup.name)).all():
        out["clients" if r.kind == "client" else "warehouses"].append(r.name)
    return out


def sync_lookups(session, actor_id):
    """Copy every client name and warehouse name the source has into source_lookups (the Add client suggestions).
    Only adds; a name is the source's own spelling, so picking it can't be a typo."""
    from database import source_sync
    try:
        pairs = source_sync.source_clients()
    except source_sync.SourceError as e:
        raise ServiceError(str(e), 502)
    have = {(r.kind, r.name.strip().lower()) for r in session.query(SourceLookup)}
    added = {"client": [], "warehouse": []}
    for p in pairs:
        for kind, name in (("client", p["client_name"]), ("warehouse", p["warehouse"])):
            name = (name or "").strip()
            if name and (kind, name.lower()) not in have:
                session.add(SourceLookup(kind=kind, name=name[:255]))
                have.add((kind, name.lower()))
                added[kind].append(name)
    if added["client"] or added["warehouse"]:
        audit_svc.audit(session, actor_id, "lookups.sync", "source names",
                        f"{len(added['client'])} client name(s), {len(added['warehouse'])} warehouse(s) added")
    session.commit()
    return {"clients_added": added["client"], "warehouses_added": added["warehouse"], "pairs": len(pairs)}


def _check_in_source(session, client_name: str, warehouse: str):
    """A client is only synced when its name + warehouse match a source row, so refuse a pair the source doesn't have
    (typo, wrong alias). Source unreachable: both names must at least be known source spellings (Sync names)."""
    from database import source_sync
    want = (client_name.strip().lower(), warehouse.strip().lower())
    try:
        pairs = source_sync.source_clients()
    except source_sync.SourceError:
        known = {(r.kind, r.name.strip().lower()) for r in session.query(SourceLookup)}
        if ("client", want[0]) in known and ("warehouse", want[1]) in known:
            return
        raise ServiceError(f'The source database can\'t be reached and "{client_name}" / "{warehouse}" is not a known '
                           "source spelling. Pick the names from the suggestions, or try again when the source is back.")
    if any((p["client_name"].lower(), p["warehouse"].lower()) == want for p in pairs):
        return
    others = sorted({p["warehouse"] for p in pairs if p["client_name"].lower() == want[0] and p["warehouse"]})
    if others:
        raise ServiceError(f'"{client_name}" is in the source only with warehouse: {", ".join(others)}. Pick one of these.')
    raise ServiceError(f'"{client_name}" with warehouse "{warehouse}" is not in the source database, so the sync would '
                       "find no shipments. Check the spelling: pick it from the suggestions or from New in source "
                       "(click Sync names first if it is new).")


def new_source_clients(session):
    """The source's client + warehouse pairs that are not a client here yet (a deleted one is listed too: adding it
    restores it). Source unreachable: an error message instead of a list, the Admin page still works."""
    from database import source_sync
    try:
        pairs = source_sync.source_clients()
    except source_sync.SourceError as e:
        return {"error": str(e), "clients": []}
    key = lambda n, w: ((n or "").strip().lower(), (w or "").strip().lower())        # noqa: E731
    have = {key(c.client_name, c.warehouse): c for c in session.query(Client)}
    out = []
    for p in pairs:
        c = have.get(key(p["client_name"], p["warehouse"]))
        if c is None or c.deleted_at is not None:
            out.append({"client_name": p["client_name"], "warehouse": p["warehouse"], "rows": p["rows"],
                        "deleted": c is not None})
    return {"error": None, "clients": out}


def display_name(client_name: str, warehouse: str) -> str:
    return f"{client_name} - {warehouse}" if warehouse else client_name


def client_dict(c: Client) -> dict:
    session = object_session(c)
    flow = flows.source_of(session, c) if session is not None else None     # what Create would use for this client
    return {"id": c.id, "name": c.name, "slug": c.slug,
            "client_name": c.client_name, "warehouse": c.warehouse,
            "flow_slug": slugify(c.client_name),        # the clients/<flow_slug>/ code folder
            "tms_customer_no": c.tms_customer_no,
            "tradelanes": [{"carrier": t.carrier, "container_type": t.container_type, "customer_no": t.customer_no,
                            "tradelane_no": t.tradelane_no} for t in c.tradelanes],
            "is_active": c.is_active, "user_count": len(c.grants),
            "flow_source": flow["source"] if flow else None,        # "mapping" | "file" | None (no field mapping yet)
            "mapping_version": flow.get("version") if flow else None,
            "ready": bool(tradelanes.has_customer_no(c) and c.tradelanes and c.warehouse and flow)}


def list_clients(session):
    return [client_dict(c) for c in session.query(Client).filter(Client.deleted_at.is_(None))
            .order_by(Client.client_name, Client.warehouse)]


def _check_client_free(session, client_name: str, warehouse: str, slug: str, exclude_id=None):
    q = session.query(Client).filter(
        (func.lower(Client.client_name) == client_name.lower()) & (func.lower(Client.warehouse) == warehouse.lower())
        | (Client.slug == slug))
    if exclude_id:
        q = q.filter(Client.id != exclude_id)
    if q.first():
        raise ServiceError(f'"{display_name(client_name, warehouse)}" already exists', 409)


def _lane_key(carrier, container_type):
    return carrier, tradelanes.type_key(container_type)


def lane_label(carrier, container_type) -> str:
    return f"{carrier} / {container_type}" if container_type else f"{carrier} / any type"


def _set_tradelanes(session, c: Client, rows) -> None:
    """Replace the client's trade lanes with [{"carrier", "container_type", "tradelane_no", "customer_no"}]: the carrier
    is ALL or a TMS carrier shortcut, the container type optional (empty = any type); each (carrier, type) at most once.
    The customer no. is optional (empty = a less specific row's, else the client's own); empty rows are ignored."""
    clean = {}
    allowed = tradelanes.choices(session)
    for r in rows:
        no = _clean(r.get("tradelane_no"))
        carrier = _clean(r.get("carrier")).upper()
        ctype = " ".join(_clean(r.get("container_type")).upper().split()) or None
        customer_no = _clean(r.get("customer_no")) or None
        if not no and not customer_no and not ctype and carrier in ("", tradelanes.ALL):
            continue
        if carrier not in allowed:
            raise ServiceError(f'Trade lane carrier must be one of: {", ".join(allowed)} (add new ones in Admin > Carriers)')
        if ctype and len(ctype) > 40:
            raise ServiceError(f"Container type {ctype!r} is too long")
        if not no:
            raise ServiceError(f"Enter the trade lane no. for {lane_label(carrier, ctype)}")
        key = _lane_key(carrier, ctype)
        if key in clean:
            raise ServiceError(f"{lane_label(carrier, ctype)} is on more than one row — keep one")
        clean[key] = (carrier, ctype, no, customer_no)
    # change the rows in place: new rows are inserted before removed ones are deleted, which would trip the
    # one-row-per-(carrier, type) key when a lane is only being renumbered
    have = {_lane_key(t.carrier, t.container_type): t for t in c.tradelanes}
    for key, t in have.items():
        if key not in clean:
            c.tradelanes.remove(t)
    session.flush()
    for key, (carrier, ctype, no, customer_no) in clean.items():
        if key in have:
            t = have[key]
            t.container_type, t.tradelane_no, t.customer_no = ctype, no, customer_no
        else:
            c.tradelanes.append(ClientTradeLane(carrier=carrier, container_type=ctype, tradelane_no=no,
                                                customer_no=customer_no))


# ── deleting a client: its setup goes, its synced data stays ────────────────────────────────────────────────────

_ACTIVE_JOBS = ("queued", "running")


def _live_client(session, client_id) -> Client:
    c = session.get(Client, client_id)
    if not c or c.deleted_at is not None:
        raise ServiceError("Client not found", 404)
    return c


def client_delete_info(session, client_id):
    """What deleting this client removes and what it keeps (shown in the confirm dialog)."""
    c = _live_client(session, client_id)
    count = lambda q: q.scalar() or 0                                       # noqa: E731
    return {"id": c.id, "name": c.name,
            # removed
            "mapping_versions": count(session.query(func.count(ClientMapping.id)).filter(ClientMapping.client_id == c.id)),
            "tradelanes": len(c.tradelanes), "users": len(c.grants),
            # kept
            "shipments": count(session.query(func.count(Shipment.id)).filter(Shipment.client_id == c.id)),
            "created_in_tms": count(session.query(func.count(Shipment.id))
                                    .filter(Shipment.client_id == c.id, Shipment.tms_status == "done")),
            "jobs": count(session.query(func.count(TmsJob.id)).filter(TmsJob.client_id == c.id)),
            "active_jobs": count(session.query(func.count(TmsJob.id))
                                 .filter(TmsJob.client_id == c.id, TmsJob.status.in_(_ACTIVE_JOBS)))}


def delete_client(session, actor_id, client_id, confirm_name):
    """Delete the client's SETUP — its mapping (every version), trade lanes and user access — and hide the client
    everywhere (Admin, the users' pages, the source sync). Its shipments, containers, files, jobs and videos are KEPT:
    adding the same client + warehouse again restores it with all of them. Refused while one of its jobs is queued or
    running, and unless `confirm_name` is the client's name."""
    c = _live_client(session, client_id)
    if (confirm_name or "").strip() != c.name:
        raise ServiceError(f'Type the client name "{c.name}" exactly to confirm')
    info = client_delete_info(session, client_id)
    if info["active_jobs"]:
        raise ServiceError(f"{c.name} has {info['active_jobs']} job(s) queued or running — wait for them to finish "
                           "before deleting", 409)
    gone = dict(synchronize_session=False)
    mapping_ids = [i for (i,) in session.query(ClientMapping.id).filter(ClientMapping.client_id == c.id)]
    if mapping_ids:
        session.query(ClientMappingRow).filter(ClientMappingRow.mapping_id.in_(mapping_ids)).delete(**gone)
        session.query(ClientMapping).filter(ClientMapping.id.in_(mapping_ids)).delete(**gone)
    session.query(ClientTradeLane).filter(ClientTradeLane.client_id == c.id).delete(**gone)
    session.query(UserClientAccess).filter(UserClientAccess.client_id == c.id).delete(**gone)
    c.is_active = False
    c.tms_customer_no = None
    c.deleted_at = datetime.datetime.utcnow()
    audit_svc.audit(session, actor_id, "client.delete", c.name,
                    f"removed: {info['mapping_versions']} mapping version(s), {info['tradelanes']} trade lane(s), "
                    f"{info['users']} user grant(s); kept: {info['shipments']} shipment(s) "
                    f"({info['created_in_tms']} created in TMS), {info['jobs']} job(s)")
    session.commit()
    session.expire_all()
    return {"deleted": client_id, "name": info["name"], "kept_shipments": info["shipments"]}


def _restore_deleted(session, actor_id, client_name: str, warehouse: str):
    """A deleted client with this name + warehouse, brought back (with its old shipments), or None."""
    c = (session.query(Client).filter(Client.deleted_at.isnot(None),
                                      func.lower(Client.client_name) == client_name.lower(),
                                      func.lower(Client.warehouse) == warehouse.lower()).first())
    if c is None:
        return None
    c.deleted_at, c.is_active = None, True
    audit_svc.audit(session, actor_id, "client.restore", c.name, "added again: its kept shipments are back")
    return c


def create_client(session, actor_id, data):
    client_name = _need(data.get("client_name"), "Client name")
    warehouse = _need(data.get("warehouse"), "Warehouse")
    name = display_name(client_name, warehouse)
    slug = slugify(name)
    if not slugify(client_name):
        raise ServiceError("Client name must contain letters or digits")
    _check_in_source(session, client_name, warehouse)
    old = _restore_deleted(session, actor_id, client_name, warehouse)
    if old is not None:                         # the same client was deleted before: bring it back with its shipments
        old.tms_customer_no = _clean(data.get("tms_customer_no")) or None
        _set_tradelanes(session, old, data.get("tradelanes") or [])
        session.commit()
        return client_dict(old)
    _check_client_free(session, client_name, warehouse, slug)
    c = Client(client_name=client_name, warehouse=warehouse, name=name, slug=slug,
               tms_customer_no=_clean(data.get("tms_customer_no")) or None,
               )
    session.add(c)
    _set_tradelanes(session, c, data.get("tradelanes") or [])
    audit_svc.audit(session, actor_id, "client.create", name)
    session.commit()
    return client_dict(c)


def update_client(session, actor_id, client_id, data):
    c = _live_client(session, client_id)
    changes = []
    # The client name is permanent (it names the flow code folder); the warehouse can be
    # corrected, which renames the client and its URL slug.
    if "warehouse" in data and _clean(data["warehouse"]) != c.warehouse:
        warehouse = _need(data["warehouse"], "Warehouse")
        name = display_name(c.client_name, warehouse)
        slug = slugify(name)
        _check_client_free(session, c.client_name, warehouse, slug, exclude_id=c.id)
        _check_in_source(session, c.client_name, warehouse)
        changes.append(f"warehouse {c.warehouse!r} -> {warehouse!r}")
        c.warehouse, c.name, c.slug = warehouse, name, slug
    if "tms_customer_no" in data:
        new = _clean(data["tms_customer_no"]) or None
        if new != c.tms_customer_no:
            changes.append(f"tms_customer_no: {c.tms_customer_no!r} -> {new!r}")
            c.tms_customer_no = new
    if "tradelanes" in data:
        lanes = lambda: {lane_label(t.carrier, t.container_type): (t.customer_no, t.tradelane_no) for t in c.tradelanes}  # noqa: E731
        before = lanes()
        _set_tradelanes(session, c, data["tradelanes"] or [])
        after = lanes()
        if before != after:
            changes.append(f"trade lanes: {before} -> {after}")
    if "is_active" in data and bool(data["is_active"]) != c.is_active:
        c.is_active = bool(data["is_active"])
        changes.append(f"is_active -> {c.is_active}")
    if changes:
        audit_svc.audit(session, actor_id, "client.update", c.name, "; ".join(changes))
    session.commit()
    return client_dict(c)
