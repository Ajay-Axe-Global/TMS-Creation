"""
"Edit all": values a user types on the client page because the source is not up to date yet (the Excel -> source
database load can take ~20 minutes, and some orders cannot wait).

An edited value is written into the shipment's / container's own column (so Preview, Create and the table use it
like any other value) AND remembered in its `edits` JSON:

    edits = {column: {"value": <as stored, JSON-able>, "source": <what the source says>, "by": username, "at": iso}}

A source sync never overwrites it: the sync records its own value as "source" and puts the user's value back
(reapply()). "Reset to source" (reset()) puts the source values back and forgets the edits. A container that already
has a TMS order is never edited (and never synced).
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from helpers import container_types as ctypes
from helpers.convert import parse_date, parse_number
from helpers.shipment_rules import build_remarks

# (column, label, kind) — kind: text | date | number | upper (codes typed in capitals)
SHIPMENT_FIELDS = (
    ("itos_no", "ITOS no.", "text"),
    ("client_ref", "Client ref", "text"),
    ("tms_customer_ref", "TMS customer ref", "text"),
    ("forwarder", "Forwarder", "text"),
    ("adr_nadr", "ADR / NADR", "upper"),
    ("carrier", "Carrier", "text"),
    ("vessel_name", "Vessel", "text"),
    ("country_of_origin", "Country of origin", "upper"),
    ("country_of_destination", "Country of destination", "upper"),
    ("depot_out_from", "ATA / Depot Out From", "date"),
    ("vgm_closing_date", "VGM closing", "date"),
    ("closing_date", "Closing date", "date"),
    ("depot_out_address", "Depot Out address", "text"),
    ("depot_out_reference", "Depot Out ref", "text"),
    ("depot_out_date", "Depot Out booked", "date"),
    ("depot_in_address", "Depot In address", "text"),
    ("depot_in_reference", "Depot In ref", "text"),
    ("depot_in_date", "Depot In booked", "date"),
    ("remarks", "Remarks", "text"),
)
CONTAINER_FIELDS = (
    # each container of a BL can have its own ITOS no. (the source gives one per container); empty = the shipment's
    ("itos_no", "ITOS no.", "text"),
    ("container_type", "Type", "upper"),
    ("seal_no", "Seal", "text"),
    ("goods", "Goods", "text"),
    ("qty", "Qty", "number"),
    ("gross_weight", "Gross weight", "number"),
    ("net_weight", "Net weight", "number"),
    # this container's own Lines values; empty = the shipment's (shown greyed in the form)
    ("depot_out_address", "Depot Out address", "text"),
    ("depot_out_reference", "Depot Out ref", "text"),
    ("depot_out_date", "Depot Out booked", "date"),
    ("depot_in_address", "Depot In address", "text"),
    ("depot_in_reference", "Depot In ref", "text"),
    ("depot_in_date", "Depot In booked", "date"),
)
_KIND = {c: k for c, _l, k in SHIPMENT_FIELDS + CONTAINER_FIELDS}
_LABEL = {c: l for c, l, _k in SHIPMENT_FIELDS + CONTAINER_FIELDS}
_LIMITS = {"country_of_origin": 10, "country_of_destination": 10, "adr_nadr": 40, "carrier": 60, "container_type": 40,
           "seal_no": 60, "remarks": 255, "depot_out_address": 255, "depot_in_address": 255}
# a container's own value for these wins over the shipment's (the source gives some per container): editing the
# shipment's value makes the not-created containers follow it (their own value is set to "the shipment's")
FOLLOW_SHIPMENT = ("itos_no", "client_ref", "tms_customer_ref", "forwarder", "adr_nadr", "carrier", "vessel_name",
                   "country_of_origin", "country_of_destination", "closing_date", "depot_out_from", "vgm_closing_date",
                   "depot_out_date", "depot_in_date", "depot_out_address", "depot_in_address", "depot_in_reference",
                   "depot_out_reference", "remarks")


class EditRejected(ValueError):
    """A typed value that cannot be used (the message says which and why)."""


# ── values: column <-> JSON <-> what the form shows ─────────────────────────────────────────────────────────────────

def to_json(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()[:10]
    if isinstance(value, Decimal):
        return str(value.normalize()) if value == value.to_integral() else str(value)
    return value


def from_json(column, value):
    if value is None:
        return None
    kind = _KIND.get(column, "text")
    if kind == "date":
        return datetime.date.fromisoformat(str(value)[:10])
    if kind == "number":
        return Decimal(str(value))
    return value


def shown(column, value) -> str:
    """What the form shows: dates as dd/mm/yyyy, numbers without trailing zeros."""
    if value is None:
        return ""
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value == value.to_integral() else format(value, "f")
    return str(value)


def parse(column, text):
    """The typed text as the column's value (None = empty). Raises EditRejected."""
    label = _LABEL.get(column, column)
    t = (text if isinstance(text, str) else ("" if text is None else str(text))).strip()
    if not t:
        return None
    kind = _KIND[column]
    if kind == "date":
        try:
            d = datetime.datetime.strptime(t, "%d/%m/%Y").date()
        except ValueError:
            try:
                d = parse_date(t)
            except ValueError:
                d = None
        if not d or not 2000 <= d.year <= 2100:
            raise EditRejected(f"{label}: '{t}' is not a date — type it as dd/mm/yyyy")
        return d
    if kind == "number":
        try:
            n = parse_number(t)
        except ValueError:
            n = None
        if n is None or n < 0:
            raise EditRejected(f"{label}: '{t}' is not a number")
        return n
    if kind == "upper":
        t = t.upper()
    if column == "container_type":
        code = ctypes.to_code(t)
        if not code:
            raise EditRejected(f"Type: '{t}' is not a TMS container type (for example 40HC, 20FT, 40HC RF)")
        return code
    if len(t) > _LIMITS.get(column, 120):
        raise EditRejected(f"{label}: longer than {_LIMITS.get(column, 120)} characters")
    return t


# ── edit / sync / reset ─────────────────────────────────────────────────────────────────────────────────────────────

def _now():
    return datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z"


def set_value(obj, column, value, by: str, auto: bool = False) -> bool:
    """Put a user's value on obj (shipment or container) and remember it. False when it is what obj has already."""
    edits = dict(obj.edits or {})
    current = getattr(obj, column)
    if current == value and column not in edits:
        return False
    if column in edits:
        source = edits[column].get("source")
    else:
        source = to_json(current)                        # what the source said before the first edit
    if to_json(value) == source:                         # typed back to what the source says: no longer an edit
        edits.pop(column, None)
    else:
        edits[column] = {"value": to_json(value), "source": source, "by": by, "at": _now(),
                         **({"auto": True} if auto else {})}         # auto = made from other edited values
    setattr(obj, column, value)
    obj.edits = edits or None
    return True


def reapply(obj, values: dict) -> dict:
    """A sync is about to write `values` (column -> source value) on obj: for an edited column, remember the source's
    value and write the user's instead. Returns the values to write."""
    if not obj.edits:
        return values
    edits = dict(obj.edits)
    out = dict(values)
    for column, e in edits.items():
        if column in out:
            edits[column] = {**e, "source": to_json(out[column])}
            out[column] = from_json(column, e.get("value"))
    obj.edits = edits
    return out


def freeze_created(shipment, columns) -> None:
    """The shipment's values in `columns` are about to change on a partly created BL: a container already created in
    TMS keeps showing what it was created with — a value it took from the shipment is first copied onto it."""
    for c in shipment.containers:
        if not c.tms_order_no:
            continue
        for column in columns:
            if hasattr(type(c), column) and getattr(c, column) is None:
                setattr(c, column, getattr(shipment, column))


def reset(obj) -> list[str]:
    """Back to what the source says (the last value a sync gave). Returns the columns put back."""
    back = []
    for column, e in (obj.edits or {}).items():
        setattr(obj, column, from_json(column, e.get("source")))
        back.append(column)
    obj.edits = None
    return back


def marks(obj) -> dict:
    """{column: {"by", "at", "source" (as shown)}} for the page's ✎ markers."""
    return {c: {"by": e.get("by"), "at": e.get("at"), "source": shown(c, from_json(c, e.get("source")))}
            for c, e in (obj.edits or {}).items()}


def apply(shipment, body: dict, by: str) -> list[str]:
    """Save a user's "Edit all": body = {"shipment": {column: text}, "containers": {container no.: {column: text}}}
    (only the fields that changed). Everything is checked first; nothing is saved when one value is refused.
    Returns what changed, for the audit. Raises EditRejected."""
    ship_in = body.get("shipment") or {}
    cont_in = body.get("containers") or {}
    if not isinstance(ship_in, dict) or not isinstance(cont_in, dict):
        raise EditRejected("Nothing to save.")
    allowed_s = {c for c, _l, _k in SHIPMENT_FIELDS}
    allowed_c = {c for c, _l, _k in CONTAINER_FIELDS}
    by_no = {c.container_no.upper(): c for c in shipment.containers}

    # 1. check everything
    ship_vals = {}
    for column, text in ship_in.items():
        if column not in allowed_s:
            raise EditRejected(f"'{column}' cannot be edited")
        ship_vals[column] = parse(column, text)
    cont_vals = {}
    for no, fields in cont_in.items():
        c = by_no.get(str(no).strip().upper())
        if c is None:
            raise EditRejected(f"Container {no} is not one of this shipment's containers")
        if c.tms_order_no:
            raise EditRejected(f"Container {c.container_no} is already created in TMS — it can no longer be edited")
        if not isinstance(fields, dict):
            raise EditRejected("Nothing to save.")
        vals = {}
        for column, text in fields.items():
            if column not in allowed_c:
                raise EditRejected(f"'{column}' cannot be edited on a container")
            vals[column] = parse(column, text)
        cont_vals[c] = vals

    # 2. save (the containers already created keep their values; the remarks may follow the dates)
    moving = [c for c, v in ship_vals.items() if getattr(shipment, c) != v]
    if {"vgm_closing_date", "closing_date"} & set(moving):
        moving.append("remarks")
    freeze_created(shipment, moving)
    changed = []
    for column, value in ship_vals.items():
        if set_value(shipment, column, value, by):
            changed.append(_LABEL[column])
        if column in FOLLOW_SHIPMENT:                    # the containers still to create follow the shipment's value
            for c in shipment.containers:
                if not c.tms_order_no and getattr(c, column, None) is not None:
                    set_value(c, column, None, by)
    # the remarks are made from the VGM and closing dates: they follow them unless the remarks themselves were typed
    typed_remarks = not ((shipment.edits or {}).get("remarks") or {"auto": True}).get("auto")
    if ({"vgm_closing_date", "closing_date"} & ship_vals.keys()) and "remarks" not in ship_vals and not typed_remarks:
        fresh = build_remarks(shipment.vgm_closing_date, shipment.closing_date)
        if fresh != shipment.remarks:
            set_value(shipment, "remarks", fresh, by, auto=True)
            changed.append("Remarks (from the dates)")
    for c, vals in cont_vals.items():
        for column, value in vals.items():
            if set_value(c, column, value, by):
                changed.append(f"{c.container_no} {_LABEL[column]}")
    return changed


def form(shipment) -> dict:
    """What the Edit-all form shows: every field with its value, and whether it was edited (with the source's)."""
    sm = marks(shipment)
    return {
        "shipment_fields": [{"column": c, "label": l, "kind": k, "value": shown(c, getattr(shipment, c)),
                             "edited": sm.get(c)} for c, l, k in SHIPMENT_FIELDS],
        "container_fields": [{"column": c, "label": l, "kind": k,
                              # empty on a container = the shipment's value: shown greyed in the empty field
                              "inherits": shown(c, getattr(shipment, c)) if hasattr(shipment, c) else ""}
                             for c, l, k in CONTAINER_FIELDS],
        "containers": [{"container_no": c.container_no, "created": bool(c.tms_order_no), "tms_order_no": c.tms_order_no,
                        "values": {col: shown(col, getattr(c, col)) for col, _l, _k in CONTAINER_FIELDS},
                        "edited": marks(c)} for c in shipment.containers],
        "has_edits": bool(shipment.edits) or any(c.edits for c in shipment.containers),
    }
