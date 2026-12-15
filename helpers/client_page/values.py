"""
What the customer page shows: lane choices, per-container values, filters, route checks.
"""
import datetime
import re

from database.models import Shipment, ShipmentContainer, ShipmentFile
from helpers import jobs, tradelanes
from sqlalchemy import and_, func, or_


_ROUTE_VALUE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/-]{0,59}$")    # a TMS customer no. / trade lane no.


def lane_choices(client) -> list[dict]:
    """The customer no. / trade lane pairs set up for this client in Admin > Clients — what Edit offers first."""
    out, seen = [], set()
    for row in client.tradelanes:
        customer = row.customer_no or client.tms_customer_no or ""
        pair = (customer, row.tradelane_no)
        if pair in seen:
            continue
        seen.add(pair)
        rule = ("any carrier" if row.carrier == tradelanes.ALL else row.carrier) +                (f" · {row.container_type}" if row.container_type else "")
        out.append({"customer_no": customer, "tradelane_no": row.tradelane_no, "rule": rule})
    return out


# What the page shows per container, because the source may give each container of a BL its own: a container's own
# value, else the shipment's (and `own` lists the ones that are really its own)
PER_CONTAINER_VIEW = ("client_ref", "tms_customer_ref", "forwarder", "carrier", "vessel_name", "depot_out_from", "vgm_closing_date", "depot_out_reference",
                      "depot_out_date", "depot_in_date", "remarks", "product")


def _container_values(c, s) -> dict:
    out = {}
    for k in PER_CONTAINER_VIEW:
        v = getattr(c, k)
        v = v if v is not None else getattr(s, k)
        out[k] = v.isoformat() if hasattr(v, "isoformat") else v
    out["ata_date"] = out["depot_out_from"]
    out["own"] = [k for k in PER_CONTAINER_VIEW if getattr(c, k) is not None]
    return out


# What a search looks in (any month): the shipment's own text, any of its containers', any attached file's name
SEARCH_SHIPMENT = (Shipment.itos_no, Shipment.client_ref, Shipment.tms_customer_ref, Shipment.forwarder, Shipment.carrier,
                   Shipment.vessel_name, Shipment.remarks, Shipment.bl_number, Shipment.tms_file_no,
                   Shipment.depot_in_address, Shipment.depot_out_address)
SEARCH_CONTAINER = (ShipmentContainer.container_no, ShipmentContainer.tms_customer_ref, ShipmentContainer.forwarder,
                    ShipmentContainer.container_type, ShipmentContainer.seal_no, ShipmentContainer.tms_order_no,
                    ShipmentContainer.tms_file_no, ShipmentContainer.itos_no,
                    ShipmentContainer.goods, ShipmentContainer.depot_out_address)


def _shown_filter(month: str, q: str):
    """The WHERE for what the page shows: a search looks at every month; otherwise one ATA month ("2026-11"), where a
    shipment without an ATA counts as the current month; "all" = everything."""
    if q:
        like = lambda col: func.lower(col).contains(q.lower(), autoescape=True)
        return or_(*map(like, SEARCH_SHIPMENT),
                   Shipment.containers.any(or_(*map(like, SEARCH_CONTAINER))),
                   Shipment.files.any(like(ShipmentFile.original_name)))
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", month or "")
    if month == "all" or not m or not 1 <= int(m.group(2)) <= 12:
        return None if month == "all" else _shown_filter(datetime.date.today().strftime("%Y-%m"), "")
    y, mo = int(m.group(1)), int(m.group(2))
    start = datetime.date(y, mo, 1)
    end = datetime.date(y + (mo == 12), mo % 12 + 1, 1)
    in_month = and_(Shipment.depot_out_from >= start, Shipment.depot_out_from < end)
    today = datetime.date.today()
    return or_(in_month, Shipment.depot_out_from.is_(None)) if (y, mo) == (today.year, today.month) else in_month


def route_view(client, s, code_of) -> dict:
    """The customer no. / trade lane a Create would use (a user's own wins over the rule) and the rule's, for the page."""
    rule_customer, rule_lane = tradelanes.route_for(client, code_of(s.carrier), jobs.shipment_type(s))
    edited = bool(s.route_customer_no or s.route_tradelane_no)
    customer = s.route_customer_no or rule_customer
    if s.route_tradelane_no and not customer:
        customer = client.tms_customer_no or None
    return {"customer_no": customer, "tradelane_no": s.route_tradelane_no or rule_lane, "route_edited": edited,
            "route_customer_own": bool(s.route_customer_no), "route_lane_own": bool(s.route_tradelane_no),
            "rule_customer_no": rule_customer, "rule_tradelane_no": rule_lane,
            "route_set_by": s.route_set_by, "route_set_at": s.route_set_at.isoformat() if s.route_set_at else None}


def _chosen_containers(body: dict):
    """{shipment id: [container no. ...]} from a request's "containers" (keys may come as strings); {} when not given,
    False when it is not that shape."""
    raw = body.get("containers")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        return False
    out = {}
    for k, nos in raw.items():
        try:
            sid = int(k)
        except (TypeError, ValueError):
            return False
        if not isinstance(nos, list) or not all(isinstance(n, str) and len(n) <= 40 for n in nos):
            return False
        out[sid] = [n.strip() for n in nos if n.strip()]
    return out
