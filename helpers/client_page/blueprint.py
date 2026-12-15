"""
make_blueprint(): the customer page's blueprint, assembled from the route groups.
"""
from pathlib import Path

from database.models import Client, Shipment
from flask import abort, Blueprint, g, jsonify
from helpers import jobs
from helpers.convert import slugify

from helpers.client_page import file_routes, page_routes, shipment_routes


VIEWS = Path(__file__).resolve().parent.parent.parent / "views"      # the one page every customer shares


def make_blueprint(flow_slug: str | None = None) -> Blueprint:
    """The page for one customer's flow. With no slug it is the generic page (clients/__init__.py registers it last):
    it serves every customer that has no client file yet — the data and Sync work, Create stays off."""
    generic = flow_slug is None
    bp = (Blueprint("generic_client_page", __name__, template_folder=str(VIEWS), url_prefix="/app/<flow_slug>")
          if generic else Blueprint(flow_slug, __name__, template_folder=str(VIEWS), url_prefix=f"/app/{flow_slug}"))

    if generic:
        @bp.url_value_preprocessor
        def _take_flow(endpoint, values):
            g.flow_slug = (values or {}).pop("flow_slug", "")

    def client_or_404(session, client_slug: str) -> Client:
        """An active client whose customer name belongs to this flow; anything else is not."""
        client = session.query(Client).filter_by(slug=client_slug, is_active=True).first()
        if not client or slugify(client.client_name) != (g.flow_slug if generic else flow_slug):
            abort(404)
        return client

    def shipment_or_404(session, client: Client, shipment_id: int) -> Shipment:
        shipment = session.get(Shipment, shipment_id)
        if shipment is None or shipment.client_id != client.id:
            abort(404)
        return shipment

    def editable_or_409(shipment):
        if shipment.tms_status not in jobs.QUEUEABLE:
            return jsonify({"error": "This shipment is already queued or created — its files can no longer be changed."}), 409
        return None

    # the routes, one module per group (they get the lookups above that they use)
    page_routes.register(bp, client_or_404)
    shipment_routes.register(bp, client_or_404, shipment_or_404)
    file_routes.register(bp, client_or_404, shipment_or_404, editable_or_409)

    return bp
