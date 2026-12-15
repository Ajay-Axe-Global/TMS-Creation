"""
Admin > Carriers, Goods and Addresses: the three lookup tables every client shares.
"""
from database.models import Carrier, Client, ClientTradeLane, DepotAddress, Goods
from helpers import addresses as address_svc, audit as audit_svc, carriers as carrier_svc, goods as goods_svc, tradelanes
from sqlalchemy import func

from admin.service.common import ServiceError, _need


# ── Carriers (shipping lines: TMS shortcut + the spellings the source uses) ────────────────

def carrier_dict(c: Carrier) -> dict:
    # the shortcut is always one of the names the source can use, so it is listed too
    return {"id": c.id, "code": c.code, "names": ", ".join(carrier_svc.split_names(f"{c.code}, {c.names}"))}


def list_carriers(session):
    return [carrier_dict(c) for c in session.query(Carrier).order_by(Carrier.code)]


def _carrier_names(session, names, code, exclude_id=None) -> str:
    """The cleaned spellings; a spelling already used by another carrier would make the match ambiguous."""
    cleaned = carrier_svc.split_names(names)
    others = {}
    for o in session.query(Carrier).all():
        if o.id != exclude_id:
            for n in [o.code, *carrier_svc.split_names(o.names)]:
                others.setdefault(n, o.code)
    for n in [code, *cleaned]:
        if n in others:
            raise ServiceError(f'"{n}" already belongs to carrier {others[n]}', 409)
    return ", ".join(n for n in cleaned if n != code)


def create_carrier(session, actor_id, data):
    code = " ".join(_need(data.get("code"), "TMS carrier shortcut").upper().split())
    if len(code) > 20 or "," in code:
        raise ServiceError("The TMS carrier shortcut must be short, e.g. MSK")
    if code == tradelanes.ALL:
        raise ServiceError(f'"{tradelanes.ALL}" is reserved for the lane that applies to every carrier')
    c = Carrier(code=code, names=_carrier_names(session, data.get("names"), code))
    session.add(c)
    audit_svc.audit(session, actor_id, "carrier.create", code, c.names)
    session.commit()
    return carrier_dict(c)


def update_carrier(session, actor_id, carrier_id, data):
    """Only the spellings change: the shortcut is what trade lanes refer to."""
    c = session.get(Carrier, carrier_id)
    if not c:
        raise ServiceError("Carrier not found", 404)
    names = _carrier_names(session, data.get("names"), c.code, exclude_id=c.id)
    audit_svc.audit(session, actor_id, "carrier.update", c.code, f"{c.names!r} => {names!r}")
    c.names = names
    session.commit()
    return carrier_dict(c)


def delete_carrier(session, actor_id, carrier_id):
    c = session.get(Carrier, carrier_id)
    if not c:
        raise ServiceError("Carrier not found", 404)
    used = session.query(Client).join(ClientTradeLane).filter(ClientTradeLane.carrier == c.code).all()
    if used:
        raise ServiceError(f"{c.code} has a trade lane on {', '.join(x.name for x in used)} — remove that lane first", 409)
    audit_svc.audit(session, actor_id, "carrier.delete", c.code)
    session.delete(c)
    session.commit()
    return {"deleted": carrier_id}


# ── Goods (one list for all clients: source goods name -> TMS goods code) ───────────────────

def goods_dict(g: Goods) -> dict:
    # the code is always one of the names the source can use, so it is listed too
    return {"id": g.id, "code": g.code, "names": ", ".join(goods_svc.split_names(f"{g.code}, {g.names}"))}


def list_goods(session):
    return [goods_dict(g) for g in session.query(Goods).order_by(Goods.code)]


def _goods_names(session, names, code, exclude_id=None) -> str:
    """The cleaned spellings; a spelling already used by another goods code would make the match ambiguous."""
    cleaned = goods_svc.split_names(names)
    others = {}
    for o in session.query(Goods).all():
        if o.id != exclude_id:
            for n in [o.code, *goods_svc.split_names(o.names)]:
                others.setdefault(n, o.code)
    for n in [code, *cleaned]:
        if n in others:
            raise ServiceError(f'"{n}" already belongs to goods code {others[n]}', 409)
    return ", ".join(n for n in cleaned if n != code)


def create_goods(session, actor_id, data):
    code = " ".join(_need(data.get("code"), "TMS goods code").upper().split())
    if len(code) > 20 or "," in code:
        raise ServiceError("The TMS goods code must be short, e.g. G0018")
    g = Goods(code=code, names=_goods_names(session, data.get("names"), code))
    session.add(g)
    audit_svc.audit(session, actor_id, "goods.create", code, g.names)
    session.commit()
    return goods_dict(g)


def update_goods(session, actor_id, goods_id, data):
    """Only the spellings change: the code is what jobs look up."""
    g = session.get(Goods, goods_id)
    if not g:
        raise ServiceError("Goods not found", 404)
    names = _goods_names(session, data.get("names"), g.code, exclude_id=g.id)
    audit_svc.audit(session, actor_id, "goods.update", g.code, f"{g.names!r} => {names!r}")
    g.names = names
    session.commit()
    return goods_dict(g)


def delete_goods(session, actor_id, goods_id):
    g = session.get(Goods, goods_id)
    if not g:
        raise ServiceError("Goods not found", 404)
    audit_svc.audit(session, actor_id, "goods.delete", g.code)
    session.delete(g)
    session.commit()
    return {"deleted": goods_id}


# ── Depot addresses (one list for all clients: source depot name -> TMS address no.) ────────

def address_dict(a: DepotAddress) -> dict:
    return {"id": a.id, "name": a.name, "tms_address_no": a.tms_address_no}


def list_addresses(session):
    q = session.query(DepotAddress).order_by(func.lower(DepotAddress.name))
    return {"addresses": [address_dict(a) for a in q], "unmapped": address_svc.unmapped(session)}


def _address_fields(session, data, exclude_id=None):
    name = _need(data.get("name"), "Depot name")
    no = _need(data.get("tms_address_no"), "TMS address no.")
    if len(no) > 60 or " " in no:
        raise ServiceError("TMS address no. must be one word, e.g. 15609")
    key = address_svc.address_key(name)
    if not key:
        raise ServiceError("Depot name must contain letters or digits")
    q = session.query(DepotAddress).filter_by(name_key=key)
    if exclude_id:
        q = q.filter(DepotAddress.id != exclude_id)
    if q.first():
        raise ServiceError(f'"{name}" is already in the list (names match ignoring case, spacing and punctuation)', 409)
    return name, no, key


def create_address(session, actor_id, data):
    name, no, key = _address_fields(session, data)
    a = DepotAddress(name=name, name_key=key, tms_address_no=no)
    session.add(a)
    audit_svc.audit(session, actor_id, "address.create", name, f"-> {no}")
    session.commit()
    return address_dict(a)


def update_address(session, actor_id, address_id, data):
    a = session.get(DepotAddress, address_id)
    if not a:
        raise ServiceError("Address not found", 404)
    name, no, key = _address_fields(session, data, exclude_id=a.id)
    audit_svc.audit(session, actor_id, "address.update", a.name, f"{a.name!r}->{a.tms_address_no} => {name!r}->{no}")
    a.name, a.name_key, a.tms_address_no = name, key, no
    session.commit()
    return address_dict(a)


def delete_address(session, actor_id, address_id):
    a = session.get(DepotAddress, address_id)
    if not a:
        raise ServiceError("Address not found", 404)
    audit_svc.audit(session, actor_id, "address.delete", a.name, f"was -> {a.tms_address_no}")
    session.delete(a)
    session.commit()
    return {"deleted": address_id}
