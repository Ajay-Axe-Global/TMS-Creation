"""
What Create would type into TMS for a shipment — read-only, built exactly the way a job is (jobs.build_payload +
the client's flow + order_builder.build_job), so the user page's Preview shows the real values before anything is
queued.

    preview(session, client, shipment) -> {
        "shipment", "containers_count", "problems": [...],
        "general": [{label, value}],          the first order's General tab
        "lines": [{row, address_no, ref, booked_from, booked_until, note}], "other_rows": {from, until} | None,
        "cargo": [{good_no, quantity, gross_weight, net_weight}], "remarks",
        "per_container": {"columns": [label ...], "rows": [{"cells": [{"value", "differs"}]}]} | None
    }

With several containers the first order is filled from the first container and copied; each copy then gets its own
container no. / seal and is corrected where its values differ. per_container lists every container with its container
no. and seal, plus a column for each value that is different on at least one container (marked per cell).
"""
from engine import catalog
from helpers import flows, jobs, order_builder

MAX_SHIPMENTS = 20                  # one Preview click shows at most this many shipments

PER_CONTAINER_TEXT = "per container — see the container table"


def _diff_columns(d: dict, containers: list) -> list[tuple[str, callable, str]]:
    """(label, value of a container, value the first order was filled with) for everything a copy may correct."""
    cargo = (d.get("cargo") or [{}])[0]
    other = d.get("otherLines") or {}
    cols = [(f.label, (lambda c, k=f.key: (c.get("general") or {}).get(k, "")), str(d.get(f.key) or ""))
            for f in catalog.GENERAL if f.key in order_builder.GENERAL_FIELDS and f.key not in order_builder.SAME_ON_ALL_ORDERS]
    cols += [
        ("Other rows booked", lambda c: c.get("otherFrom"), other.get("bookedFrom")),
        ("Unload Ref", lambda c: c.get("unloadWhRef"), d.get("unloadWhRef")),
        *((f"{a} Ref", (lambda c, a=a: (c.get("rowRefs") or {}).get(a)), r) for a, r in (d.get("rowRefs") or {}).items()),
        ("Good No.", lambda c: c.get("goodNo"), cargo.get("goodNo")),
        ("Quantity", lambda c: c.get("quantity"), cargo.get("quantity")),
        ("Gross Weight", lambda c: c.get("grossWeight"), cargo.get("grossWeight")),
        ("Net Weight", lambda c: c.get("netWeight"), cargo.get("netWeight")),
        ("ADR Description", lambda c: c.get("adrDescription"), cargo.get("adrDescription")),
        ("Description 2", lambda c: c.get("description2"), cargo.get("description2")),
        ("Remarks", lambda c: c.get("remarks"), d.get("remarks")),
    ]
    s = lambda v: "" if v is None else str(v)
    # a column only when some container would really be corrected (an empty own value keeps the first order's)
    return [(label, get, s(first)) for label, get, first in cols
            if any((s(get(c)) or label in _CLEARED) and s(get(c)) != s(first) for c in containers)]


_CLEARED = {"ADR Description", "Description 2", "Unload Ref"}   # empty on a copy = emptied there, not "as the first order"


def _depot_columns(payload: dict, containers: list) -> list[tuple[str, list[dict]]]:
    """The container table's depot columns — Out Address, Out Ref, Out Date (and the same for In) — for a depot that
    differs on some container from the first order's. A depot is compared by the depot itself (its name), not by its
    TMS address no.: two depots unknown in Admin -> Addresses both show the default 75121. An address cell is "warn"
    when it is that default."""
    shipment = payload["shipment"]
    by_no = {pc["container_no"]: pc for pc in payload["containers"]}
    out = []
    for which, side, key in (("out", "Out", "depotOut"), ("in", "In", "depotIn")):
        rows = []
        for c in containers:
            dep = (by_no.get(c["containerNo"]) or {}).get(f"depot_{which}") or shipment.get(f"depot_{which}") or {}
            no, name = c.get(f"{key}No") or dep.get("address_no") or "", dep.get("name") or ""
            rows.append({"address": no + (f" ({name})" if name and name != no else ""), "name": name.upper(),
                         "ref": c.get(f"{key}Ref") or "", "date": c.get(f"{key}Date") or "",
                         "warn": bool(dep.get("address_default")),
                         "note": f'"{name}" is not in Admin → Addresses — the default address is used'
                                 if dep.get("address_default") else ""})
        first = rows[0]
        same = lambda r, f: (r["name"] if f == "address" else r[f]) == (first["name"] if f == "address" else first[f])  # noqa: E731
        if all(same(r, f) for r in rows[1:] for f in ("address", "ref", "date")):
            continue                                     # this depot is the same on every container: no columns
        out.append((f"{side} Address", [{"value": r["address"], "differs": not same(r, "address"), "warn": r["warn"],
                                         "note": r["note"]} for r in rows]))
        out.append((f"{side} Ref", [{"value": r["ref"], "differs": not same(r, "ref")} for r in rows]))
        out.append((f"{side} Date", [{"value": r["date"], "differs": not same(r, "date")} for r in rows]))
    return out


def _drawer_cell(label, own, first) -> dict:
    """A copy's value: its own; empty = the first order's (kept), except a column the copy empties."""
    own = "" if own is None else str(own)
    if label in _CLEARED:
        return {"value": own, "differs": own != first}
    return {"value": own or first or "", "differs": bool(own) and own != first}


def picker(shipment, batch_nos) -> list[dict]:
    """Every container of the BL for Preview's container list: created ones (with their TMS No. / File No., not
    choosable), and the rest with whether they are in this batch and how many own ("Separate") documents they have."""
    own = {}
    for f in shipment.files:
        for n in f.container_nos or []:
            own[str(n).upper()] = own.get(str(n).upper(), 0) + 1
    return [{"container_no": c.container_no, "container_type": c.container_type or "", "seal_no": c.seal_no or "",
             "created": bool(c.tms_order_no), "tms_order_no": c.tms_order_no or "", "tms_file_no": c.tms_file_no or "",
             "chosen": c.container_no in batch_nos, "own_files": own.get(c.container_no.upper(), 0)}
            for c in shipment.containers]


def preview(session, client, shipment, container_nos=None) -> dict:
    """container_nos: the batch to preview (None = every container that has no TMS order yet)."""
    payload, problems = jobs.build_payload(session, client, shipment, container_nos)
    batch_nos = {c["container_no"] for c in payload["containers"]}
    files = [{"name": f["name"], "doc_type": f["doc_type"], "containers": f.get("containers") or []}
             for f in payload.get("files") or []]
    flow = flows.load(session, client, payload.get("flow"))
    if flow is None:
        raise order_builder.FlowSpecError(f"There is no TMS order flow for {client.client_name} yet.")
    if not payload["containers"]:
        return {"shipment": shipment.itos_no or shipment.bl_number, "shipment_id": shipment.id,
                "containers": picker(shipment, batch_nos), "files": files, "containers_count": 0,
                "problems": problems or ["it has no containers"], "general": [], "lines": [], "other_rows": None,
                "cargo": [], "remarks": "", "per_container": None}
    job = order_builder.build_job(session, payload, [], flow)
    d, containers = job["data"], job["containers"]
    several = len(containers) > 1

    general = [{"label": "Customer", "value": d.get("customer") or ""},
               {"label": "Trade lane", "value": d.get("tradelane") or ""}]
    for f in catalog.GENERAL:
        value = str(d.get(f.key) or "")
        if several and f.group == "container":           # Container No. / Seal No.: each copy gets its own
            value = PER_CONTAINER_TEXT
        general.append({"label": f.label, "value": value})

    per_container = None
    if several:
        cols = _diff_columns(d, containers)
        dcols = _depot_columns(payload, containers)
        per_container = {
            "columns": ["Container No.", "Seal No.", *[label for label, _cells in dcols],
                        *[label for label, _g, _f in cols]],
            "rows": [{"cells": [{"value": c.get("containerNoText") or c["containerNo"], "differs": False},
                                {"value": c.get("sealNo") or "", "differs": False},
                                *[cells[i] for _label, cells in dcols],
                                *[_drawer_cell(label, get(c), first) for label, get, first in cols]]}
                     for i, c in enumerate(containers)],
            "depots_differ": bool(dcols),
        }

    first_no = containers[0]["containerNo"] if containers else ""

    return {
        "shipment": shipment.itos_no or shipment.bl_number,
        "shipment_id": shipment.id,
        "first_container": first_no if several else "",  # the General / Lines / Goods shown are this order's
        "containers": picker(shipment, batch_nos),       # the container list to choose the batch from
        "files": files,                                  # the documents this batch would attach (containers [] = All)
        "containers_count": len(containers),
        "problems": problems,
        "general": general,
        "lines": [{"row": ln["action"], "address_no": ln["addressNo"], "ref": ln["ref1"],
                   "booked_from": ln["bookedFrom"], "booked_until": ln["bookedUntil"],
                   "note": ln.get("addressNote") or ""} for ln in d["lines"]]
                 + ([{"row": "UNLOAD WH", "address_no": "", "ref": d["unloadWhRef"], "booked_from": "",
                      "booked_until": "", "note": "", "ref_only": True}] if d.get("unloadWhRef") is not None else [])
                 + [{"row": a, "address_no": "", "ref": r, "booked_from": "", "booked_until": "", "note": "",
                     "ref_only": True} for a, r in (d.get("rowRefs") or {}).items()],
        "other_rows": ({"from": d["otherLines"].get("bookedFrom", ""), "until": d["otherLines"].get("bookedUntil", "")}
                       if d.get("otherLines") else None),
        "cargo": [{"good_no": c.get("goodNo"), "quantity": c.get("quantity"), "gross_weight": c.get("grossWeight"),
                   "net_weight": c.get("netWeight"), "adr_description": c.get("adrDescription"),
                   "description2": c.get("description2")} for c in d["cargo"]],
        "remarks": d.get("remarks") or "",
        "per_container": per_container,
    }
