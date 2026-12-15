"""
One mock shipment with TWO containers for the Albemarle Packed client, to test a copy run (1 order + 1 copy) by hand.
Written straight into the app database (not the source), so a Sync neither adds nor removes it.

    python -m database.mock_albemarle              # add it (skipped when it is already there)
    python -m database.mock_albemarle <slug>       # when Albemarle Packed has more than one warehouse: pick one
    python -m database.mock_albemarle --remove     # take it out again (and its test jobs)

What it uses from the live tables, so the shipment can be sent without "unmapped" problems:
  - Depot Out / Depot In: the first two names in Admin > Addresses (or set DEPOT_OUT / DEPOT_IN below)
  - Goods: the first code in Admin > Goods and its first spelling (or set GOODS below)
Container numbers are valid ISO 6346 numbers (check digit right). All dates have a day above 12, so they read the same
whichever date order the TMS account shows.

Remember: Create on this shipment makes REAL orders in TMS when TMS_CREATE_ENABLED is on.
"""
import datetime
import sys
from decimal import Decimal

from dotenv import load_dotenv
from sqlalchemy import func

load_dotenv()                      # the APP_PG_* settings, as main.py does

from database.db import SessionLocal  # noqa: E402  (needs the settings above)
from database.models import Client, DepotAddress, Goods, Shipment, ShipmentContainer, TmsJob  # noqa: E402

BL = "MOCKALB0001"                 # the shipment's key (one BL = one shipment); --remove deletes only this one
CLIENT_NAME = "Albemarle Packed"
DEPOT_OUT = None                   # e.g. "VMR - 1147"; None = the first name in Admin > Addresses
DEPOT_IN = None                    # None = the second name in Admin > Addresses
GOODS = None                       # a spelling from Admin > Goods (e.g. "BAGS"); None = the first one there
D = datetime.date

SHIPMENT = dict(
    itos_no="ITOS-MOCK-ALB-001", client_ref="ALB-MOCK-001", carrier="MSC", vessel_name="MSC MOCK VESSEL",
    country_of_origin="US", country_of_destination="BE", adr_nadr="NADR",
    depot_out_from=D(2026, 12, 17), vgm_closing_date=D(2026, 12, 19), closing_date=D(2026, 12, 22),
    depot_out_reference="MOCK OUT REF", depot_out_date=D(2026, 12, 18),
    depot_in_reference="MOCK IN REF", depot_in_date=D(2026, 12, 21),
    remarks="MOCK TEST - DO NOT EXECUTE",
)
CONTAINERS = [
    dict(container_no="MSCU7310426", container_type="40HC", seal_no="MOCKSEAL01",
         qty=Decimal("20"), gross_weight=Decimal("18500"), net_weight=Decimal("18000")),
    dict(container_no="MEDU8456216", container_type="40HC", seal_no="MOCKSEAL02",
         qty=Decimal("18"), gross_weight=Decimal("16650.5"), net_weight=Decimal("16200")),
]


def check_digit(no10: str) -> int:
    """ISO 6346 check digit of the first 10 characters (owner code + category + serial)."""
    values, n = {str(i): i for i in range(10)}, 10
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if n % 11 == 0:
            n += 1
        values[ch] = n
        n += 1
    return sum(values[c] * 2 ** i for i, c in enumerate(no10)) % 11 % 10


def the_client(session, slug):
    q = session.query(Client).filter(func.lower(Client.client_name) == CLIENT_NAME.lower(), Client.deleted_at.is_(None))
    if slug:
        q = q.filter(Client.slug == slug)
    found = q.all()
    if not found:
        sys.exit(f'No client "{CLIENT_NAME}"' + (f" with slug {slug}" if slug else "") + " — add it in Admin first.")
    if len(found) > 1:
        sys.exit("More than one Albemarle Packed client — run again with one of: " + ", ".join(c.slug for c in found))
    return found[0]


def add(slug=None):
    for c in CONTAINERS:
        assert int(c["container_no"][-1]) == check_digit(c["container_no"][:10]), c["container_no"]
    session = SessionLocal()
    try:
        client = the_client(session, slug)
        if session.query(Shipment).filter_by(client_id=client.id, bl_number=BL).first():
            print(f"{BL} is already there for {client.name} — nothing added (use --remove first to start again).")
            return
        names = [d.name for d in session.query(DepotAddress).order_by(DepotAddress.id).limit(2)]
        out_name, in_name = DEPOT_OUT or (names[0] if names else None), DEPOT_IN or (names[-1] if names else None)
        if not (out_name and in_name):
            sys.exit("Admin > Addresses is empty — add the two depots first (or set DEPOT_OUT / DEPOT_IN).")
        goods = GOODS
        if not goods:
            g = session.query(Goods).order_by(Goods.id).first()
            goods = ((g.names or "").split(",")[0].strip() or g.code) if g else None
        if not goods:
            sys.exit("Admin > Goods is empty — add one first (or set GOODS).")

        s = Shipment(client_id=client.id, bl_number=BL, depot_out_address=out_name, depot_in_address=in_name,
                     **SHIPMENT)
        for c in CONTAINERS:
            s.containers.append(ShipmentContainer(goods=goods, depot_out_address=out_name, depot_in_address=in_name,
                                                  **{k: v for k, v in SHIPMENT.items() if k != "itos_no"},
                                                  itos_no=SHIPMENT["itos_no"], **c))
        session.add(s)
        session.commit()
        print(f"Added {BL} to {client.name} ({client.slug}): containers "
              + ", ".join(c["container_no"] for c in CONTAINERS)
              + f"; Depot Out '{out_name}', Depot In '{in_name}', goods '{goods}'.")
    finally:
        session.close()


def remove():
    session = SessionLocal()
    try:
        found = session.query(Shipment).filter_by(bl_number=BL).all()
        if not found:
            print(f"No {BL} shipment — nothing removed.")
            return
        for s in found:
            made = [c.tms_order_no for c in s.containers if c.tms_order_no]
            if made:
                print(f"Note: TMS orders {', '.join(made)} were made from {BL} — they stay in TMS; delete them there.")
            for job in session.query(TmsJob).filter_by(shipment_id=s.id).all():
                session.delete(job)                       # its logs, screenshots and videos rows go with it
            session.delete(s)                             # its containers and files go with it
        session.commit()
        print(f"Removed {BL}.")
    finally:
        session.close()


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--remove" in args:
        remove()
    else:
        add(args[0] if args else None)
