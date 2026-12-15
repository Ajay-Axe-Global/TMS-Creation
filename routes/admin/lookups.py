"""
/api/admin lookups, carriers, goods, addresses.
"""
from admin import service

from routes.admin._shared import api, body, bp


# Source names (customer / warehouse suggestions for the Add client form)
@bp.route("/lookups/sync", methods=["POST"])
@api
def lookups_sync(session, actor):
    return service.sync_lookups(session, actor)


@bp.route("/lookups", methods=["GET"])
@api
def lookups_list(session, actor):
    return service.list_lookups(session)


# Carriers
@bp.route("/carriers", methods=["GET"])
@api
def carriers_list(session, actor):
    return service.list_carriers(session)


@bp.route("/carriers", methods=["POST"])
@api
def carriers_create(session, actor):
    return service.create_carrier(session, actor, body())


@bp.route("/carriers/<int:carrier_id>", methods=["PUT"])
@api
def carriers_update(session, actor, carrier_id):
    return service.update_carrier(session, actor, carrier_id, body())


@bp.route("/carriers/<int:carrier_id>", methods=["DELETE"])
@api
def carriers_delete(session, actor, carrier_id):
    return service.delete_carrier(session, actor, carrier_id)


# Goods
@bp.route("/goods", methods=["GET"])
@api
def goods_list(session, actor):
    return service.list_goods(session)


@bp.route("/goods", methods=["POST"])
@api
def goods_create(session, actor):
    return service.create_goods(session, actor, body())


@bp.route("/goods/<int:goods_id>", methods=["PUT"])
@api
def goods_update(session, actor, goods_id):
    return service.update_goods(session, actor, goods_id, body())


@bp.route("/goods/<int:goods_id>", methods=["DELETE"])
@api
def goods_delete(session, actor, goods_id):
    return service.delete_goods(session, actor, goods_id)


# Depot addresses
@bp.route("/addresses", methods=["GET"])
@api
def addresses_list(session, actor):
    return service.list_addresses(session)


@bp.route("/addresses", methods=["POST"])
@api
def addresses_create(session, actor):
    return service.create_address(session, actor, body())


@bp.route("/addresses/<int:address_id>", methods=["PUT"])
@api
def addresses_update(session, actor, address_id):
    return service.update_address(session, actor, address_id, body())


@bp.route("/addresses/<int:address_id>", methods=["DELETE"])
@api
def addresses_delete(session, actor, address_id):
    return service.delete_address(session, actor, address_id)
