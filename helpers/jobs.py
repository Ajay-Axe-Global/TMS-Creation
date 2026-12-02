"""
The TMS job queue (DB only — no browser here, so it is easy to test).

A user selects shipments on a client page and clicks Create: enqueue() snapshots each
shipment into a TmsJob (one job per shipment, ITOS number) and marks the shipment
"queued". helpers/tms_worker.py claims jobs with claim_next() and runs them.

Rules the queue enforces:
  * one RUNNING job per user at a time (they share one TMS login/session)
  * users take turns: the user who has waited longest since their last job goes first
  * a shipment that is queued/running/created cannot be queued again
  * a shipment only queues if everything TMS needs is known: the client's customer no.
    and trade lane, and at least one container (a depot not in Admin → Addresses gets the default address no. 75121)
The attached document (the file dropped on the row) is optional; its path goes in the payload.
The job keeps a snapshot (payload), so later edits to the shipment, the client or the
address list never change a job that is queued or being retried.
"""
import datetime

from helpers import user_messages
import uuid

from sqlalchemy import text

from database.models import Client, JobLog, Shipment, TmsCredential, TmsJob
from helpers import addresses as address_svc
from helpers import carriers as carrier_svc
from helpers import flows, shipment_files, tradelanes
from helpers.convert import iso as _iso, plain_number as _num

# A shipment can be (re)queued from these states; anything else is already in flight or done.
QUEUEABLE = {"not_started", "partial", "failed", "needs_relogin", "dry_run"}   # partial = some containers still to create
ACTIVE = {"queued", "running"}
MAX_ATTEMPTS = 3


class JobError(Exception):
    """The whole request is refused (nothing is queued)."""


def _depot(session, name, reference, date, problems, label):
    """One depot line of the payload. A depot name that is not in Admin → Addresses (the source sent an address we do
    not know) does not block the shipment: its line gets the default address no. (addresses.DEFAULT_ADDRESS_NO, 75121)
    and is marked so the job log says so."""
    name = (name or "").strip()
    if not name:
        return None
    address_no = address_svc.address_no(session, name)
    default = address_no is None
    return {"name": name, "address_no": address_svc.DEFAULT_ADDRESS_NO if default else address_no,
            "address_default": default, "reference": reference, "date": _iso(date)}


# General values a container may carry on its own when they differ from the shipment's (the same names as the columns)
OWN_VALUES = ("client_ref", "tms_customer_ref", "forwarder", "adr_nadr", "carrier", "vessel_name", "country_of_origin", "country_of_destination", "closing_date",
              "depot_out_from", "vgm_closing_date", "remarks", "product")


def _own_values(c) -> dict:
    """This container's own General values (dates as ISO text); a value that is the shipment's is None."""
    return {k: (_iso(v) if hasattr(v, "isoformat") else v) for k in OWN_VALUES for v in [getattr(c, k)]}


def _own_depot(session, shipment, c, which, problems):
    """This container's own Depot Out / In — its address, reference or booked date differs from the shipment's — with
    whatever it does not have of its own taken from the shipment's; None when it has nothing of its own."""
    address, reference, date = (getattr(c, f"depot_{which}_{k}") for k in ("address", "reference", "date"))
    if not (address or reference or date):
        return None
    return _depot(session, address or getattr(shipment, f"depot_{which}_address"),
                  reference or getattr(shipment, f"depot_{which}_reference"),
                  date or getattr(shipment, f"depot_{which}_date"), problems,
                  f"Depot {which} of container {c.container_no}")


def shipment_type(shipment: Shipment) -> str | None:
    """The shipment's container type for choosing its lane: the first container's (every container must share it —
    the first order is copied, see order_builder.check_payload)."""
    return next((c.container_type for c in shipment.containers if c.container_type), None)


def remaining(shipment: Shipment) -> list:
    """The containers that have no TMS order yet (the only ones a new batch may take)."""
    return [c for c in shipment.containers if not c.tms_order_no]


def batch_containers(shipment: Shipment, container_nos=None) -> list:
    """The containers a Create / Preview works on: the chosen ones (container numbers) that have no TMS order yet, in
    the shipment's order; None = every container still to create."""
    left = remaining(shipment)
    if container_nos is None:
        return left
    want = {str(n).strip().upper() for n in container_nos}
    return [c for c in left if c.container_no.upper() in want]


def _route(client: Client, shipment: Shipment, code_of, problems: list, containers=None) -> tuple[str | None, str | None]:
    """(customer no., trade lane) for the shipment's carrier and container type. Both are chosen once, on the first
    order, and the copies keep them — so containers that would need another customer no. or lane cannot go in one
    shipment."""
    ctype = (next((c.container_type for c in containers if c.container_type), None) if containers
             else shipment_type(shipment))                # a batch: its own containers' type
    own_customer, own_lane = shipment.route_customer_no, shipment.route_tradelane_no   # set by a user on the page
    customer, lane = tradelanes.route_for(client, code_of(shipment.carrier), ctype)
    if own_lane:
        # the user chose the lane for this shipment: the rule does not decide, and the containers need not agree
        customer = own_customer or customer or client.tms_customer_no or None
        if not customer:
            problems.append(f"no TMS customer no. for the trade lane {own_lane} — set it with Edit on the page")
        return customer, own_lane
    if own_customer:
        customer = own_customer
    what = tradelanes.describe(shipment.carrier, ctype)
    if not lane:
        problems.append(f"{client.name} has no trade lane for {what} (and no lane for ALL / any type) — "
                        "add it in Admin > Clients")
        return None, None
    if not customer:
        problems.append(f"{client.name} has no TMS customer no. for {what} — add it in Admin > Clients")
    for c in (shipment.containers if containers is None else containers):
        if (tradelanes.route_for(client, code_of(c.carrier or shipment.carrier), c.container_type or ctype)[1] != lane
                or (not own_customer and tradelanes.route_for(client, code_of(c.carrier or shipment.carrier),
                                                              c.container_type or ctype)[0] != customer)):
            problems.append(f"container {c.container_no} ({tradelanes.describe(c.carrier or shipment.carrier, c.container_type)}) "
                            "needs another customer no. or trade lane than the shipment's — they are chosen once per shipment")
    return customer, lane


def build_payload(session, client: Client, shipment: Shipment, container_nos=None):
    """(payload, problems). Problems are reasons this shipment cannot be sent yet.
    container_nos: the containers of this batch (None = every container that has no TMS order yet). Containers that
    already have a TMS order are never in a payload."""
    problems: list[str] = []
    batch = batch_containers(shipment, container_nos)
    if not shipment.containers:
        problems.append("it has no containers")
    elif not remaining(shipment):
        problems.append("every container already has a TMS order")
    elif not batch:
        problems.append("none of the chosen containers can be created (they already have a TMS order)")
    code_of = carrier_svc.matcher(session)             # source carrier text -> TMS shortcut, from the carrier table
    customer, lane = _route(client, shipment, code_of, problems, batch)
    payload = {
        "client": {"id": client.id, "name": client.name, "client_name": client.client_name,
                   "warehouse": client.warehouse, "tms_customer_no": customer,
                   "tms_tradelane_no": lane},
        "shipment": {
            "id": shipment.id, "itos_no": shipment.itos_no, "intris_no": shipment.intris_no,
            "product": shipment.product, "client_ref": shipment.client_ref,
            "tms_customer_ref": shipment.tms_customer_ref, "forwarder": shipment.forwarder,
            "adr_nadr": shipment.adr_nadr,
            "bl_number": shipment.bl_number, "carrier": shipment.carrier, "carrier_code": code_of(shipment.carrier), "vessel_name": shipment.vessel_name,
            "country_of_origin": shipment.country_of_origin,
            "country_of_destination": shipment.country_of_destination,
            "depot_out_from": _iso(shipment.depot_out_from), "vgm_closing_date": _iso(shipment.vgm_closing_date),
            "closing_date": _iso(shipment.closing_date), "remarks": shipment.remarks,
            "depot_in": _depot(session, shipment.depot_in_address, shipment.depot_in_reference,
                               shipment.depot_in_date, problems, "Depot in"),
            "depot_out": _depot(session, shipment.depot_out_address, shipment.depot_out_reference,
                                shipment.depot_out_date, problems, "Depot out"),
        },
        "containers": [{"id": c.id, "container_no": c.container_no, "container_type": c.container_type,
                        "itos_no": c.itos_no,              # its own ITOS (None = the shipment's): Booking Ref etc.
                        "seal_no": c.seal_no, "goods": c.goods, "qty": _num(c.qty),
                        "gross_weight": _num(c.gross_weight), "net_weight": _num(c.net_weight),
                        **_own_values(c),
                        "carrier_code": code_of(c.carrier) if c.carrier else None,     # None = the shipment's
                        # only when this container's Depot Out / In differs from the shipment's
                        "depot_out": _own_depot(session, shipment, c, "out", problems),
                        "depot_in": _own_depot(session, shipment, c, "in", problems),
                        } for c in batch],
        "files": [],
    }
    # The documents attached to the shipment, each with the type the user put it under: the absolute path is what
    # the flow drops on that type's zone in TMS. "containers": None = All (every order of the batch, via the copy);
    # a list = Separate: only those containers' own orders. A Separate file of none of this batch's containers is left.
    in_batch = {c.container_no.upper() for c in batch}
    for f in shipment.files:
        mine = None
        if f.container_nos:
            mine = [n for n in f.container_nos if str(n).upper() in in_batch]
            if not mine:
                continue
        if shipment_files.exists(f):
            payload["files"].append({"path": str(shipment_files.absolute_path(f)), "name": f.original_name,
                                     "size": f.size, "doc_type": f.doc_type, "containers": mine})
        else:
            problems.append(f'its {f.doc_type} file "{f.original_name}" is missing on the server — upload it again')
    # Which source decides this client's field text (a published mapping, or its client file): kept in the job, so
    # publishing another mapping later never changes a job that is already queued.
    payload["flow"] = flows.source_of(session, client)
    # the client's flow may refuse what it cannot send; better here than half-created in TMS
    problems.extend(flows.problems(session, client, payload))
    return payload, problems


def log_event(session, job_id: int, kind: str, message: str) -> None:
    """A progress line for a job (what the page shows while it runs). Commits."""
    seq = session.query(JobLog).filter_by(job_id=job_id).count() + 1
    session.add(JobLog(job_id=job_id, seq=seq, section="progress", field=kind, value=message[:500]))
    session.commit()


# Progress lines that are housekeeping, not something the user should be told about: the
# "ticked Don't ask again" line is logged a split second after "calling", and must not hide
# the fact that the phone is still ringing.
QUIET_EVENTS = {"dont_ask"}


def latest_events(session, job_ids) -> dict[int, tuple[str, str]]:
    """job_id -> (kind, message) of its most recent progress line worth showing."""
    out: dict[int, tuple[str, str]] = {}
    if not job_ids:
        return out
    rows = (session.query(JobLog).filter(JobLog.job_id.in_(list(job_ids)), JobLog.section == "progress",
                                         JobLog.field.notin_(QUIET_EVENTS))
            .order_by(JobLog.job_id, JobLog.seq).all())
    for r in rows:
        out[r.job_id] = (r.field, r.value)
    return out


def enqueue(session, user_id: int, client: Client, shipment_ids, containers: dict | None = None) -> dict:
    """Queue one job per eligible shipment. Raises JobError when the request as a whole
    cannot work (no TMS login, client not set up); per-shipment problems are returned in
    `skipped` instead so the rest still queue.
    containers: {shipment id: [container no. ...]} = create only those (a batch; chosen in Preview); a shipment not in
    it gets every container that has no TMS order yet."""
    cred = session.query(TmsCredential).filter_by(user_id=user_id).first()
    if cred is None:
        raise JobError("No TMS login is set for your account — ask an administrator to add it.")
    if cred.status == "invalid":
        raise JobError("TMS rejected your stored password — ask an administrator to update it.")
    # A client without lane rules can still create shipments whose customer no. / trade lane a user set with Edit;
    # the rest are skipped with the reason (build_payload's problems).

    batch_id = str(uuid.uuid4())
    queued, skipped = [], []
    # The shipments' rows are LOCKED until this request commits: two Create clicks on the same shipment at the same
    # moment (two users, or one double click) would otherwise both see "not started" and queue it twice — two sets of
    # orders in TMS. The second request waits here, then sees "queued" and skips it. All rows are locked at once, in
    # id order, so two requests with overlapping selections cannot deadlock; populate_existing = the values read
    # after the wait, not ones this session loaded before.
    ids = [i for i in dict.fromkeys(shipment_ids) if isinstance(i, int)]
    locked = {s.id: s for s in (session.query(Shipment).filter(Shipment.id.in_(ids)).order_by(Shipment.id)
                                .with_for_update().populate_existing().all() if ids else [])}
    for sid in dict.fromkeys(shipment_ids):          # de-duplicated, order kept
        shipment = locked.get(sid) if isinstance(sid, int) else None
        if shipment is None or shipment.client_id != client.id:
            skipped.append({"shipment_id": sid, "itos_no": None, "reason": "shipment not found"})
            continue
        if shipment.tms_status not in QUEUEABLE:
            reason = {"queued": "it is already queued", "running": "it is already running",
                      "done": "it was already created in TMS"}.get(shipment.tms_status, "it cannot be queued now")
            skipped.append({"shipment_id": sid, "itos_no": shipment.itos_no, "reason": reason})
            continue
        # The LAST run of this shipment stopped after it had made something in TMS (an order / a File No. that is not
        # on a container yet): creating again could duplicate it, so a person has to look at TMS first.
        if shipment.tms_status in ("failed", "needs_relogin") and (shipment.tms_first_order_no or shipment.tms_file_no):
            ref = shipment.tms_first_order_no or ("File No. " + shipment.tms_file_no)
            skipped.append({"shipment_id": sid, "itos_no": shipment.itos_no,
                            "reason": f"the last run left TMS order {ref} unfinished — check TMS before creating again"})
            continue
        chosen = (containers or {}).get(sid, (containers or {}).get(str(sid)))    # None = every container still to create
        payload, problems = build_payload(session, client, shipment, chosen)
        if problems:
            skipped.append({"shipment_id": sid, "itos_no": shipment.itos_no, "reason": "; ".join(problems)})
            continue
        job = TmsJob(shipment_id=shipment.id, user_id=user_id, client_id=client.id, batch_id=batch_id,
                     status="queued", stage="start", max_attempts=MAX_ATTEMPTS, payload=payload,
                     container_count=len(payload["containers"]))
        session.add(job)
        shipment.tms_status = "queued"
        shipment.tms_error = None
        shipment.tms_first_order_no = shipment.tms_file_no = None     # from here on: what THIS run leaves in TMS
        session.flush()
        queued.append({"shipment_id": shipment.id, "job_id": job.id})
    session.commit()
    for q in queued:
        log_event(session, q["job_id"], "queued", "Waiting for a free browser.")
    return {"batch_id": batch_id, "queued": queued, "skipped": skipped}


_CLAIM_SQL = text("""
    UPDATE tms_jobs
       SET status = 'running', started_at = :now, attempts = attempts + 1,
           error_code = NULL, error_message = NULL, next_retry_at = NULL
     WHERE id = (
            SELECT j.id FROM tms_jobs j
             WHERE j.status = 'queued'
               AND (j.next_retry_at IS NULL OR j.next_retry_at <= :now)
               AND NOT EXISTS (SELECT 1 FROM tms_jobs r WHERE r.user_id = j.user_id AND r.status = 'running')
             ORDER BY j.priority DESC,
                      (SELECT MAX(x.started_at) FROM tms_jobs x WHERE x.user_id = j.user_id) ASC NULLS FIRST,
                      j.id ASC
             LIMIT 1)
       AND status = 'queued'
 RETURNING id
""")


def claim_next(session) -> int | None:
    """Atomically take the next runnable job (one statement, so two workers can never
    claim the same job). Returns its id, or None if nothing is runnable right now."""
    now = datetime.datetime.utcnow()
    row = session.execute(_CLAIM_SQL, {"now": now}).fetchone()
    session.commit()
    if row is None:
        return None
    job = session.get(TmsJob, row[0])
    job.shipment.tms_status = "running"
    session.commit()
    return job.id


def set_outcome(session, job: TmsJob, status: str, *, code: str | None = None, message: str | None = None,
                requeue_in: int | None = None) -> None:
    """Finish a job and mirror the result onto its shipment. Commits.

    requeue_in: put the job back in the queue after that many seconds (a transient failure)."""
    job.error_code = code
    job.error_message = (message or "")[:500] or None
    if requeue_in is not None:
        job.status = "queued"
        job.next_retry_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=requeue_in)
        job.shipment.tms_status = "queued"
        job.shipment.tms_error = user_messages.for_user("queued", code, job.error_message)
    else:
        job.status = status
        job.finished_at = datetime.datetime.utcnow()
        # a batch that finished while other containers of the BL are still to create: the shipment is partly created
        job.shipment.tms_status = "partial" if status == "done" and remaining(job.shipment) else status
        # the row shows a short professional message; the technical text stays on the job (Admin, job log)
        job.shipment.tms_error = user_messages.for_user(status, code, job.error_message)
    session.commit()


def recover_interrupted(session) -> int:
    """After a restart, any job still marked running was cut off. If it had not got past
    the start (nothing could have been created in TMS) it is queued again; otherwise it is
    failed so a person checks TMS before anything is retried."""
    n = 0
    for job in session.query(TmsJob).filter_by(status="running").all():
        n += 1
        if job.stage == "start":
            job.attempts = max(0, job.attempts - 1)          # being cut off is not the job's fault
            job.status = "queued"
            job.shipment.tms_status = "queued"
            job.shipment.tms_error = None
            session.commit()
            log_event(session, job.id, "requeued", "Re-queued after a restart.")
        else:
            set_outcome(session, job, "failed", code="interrupted",
                        message="Interrupted by a restart partway through — check TMS before retrying.")
    return n
