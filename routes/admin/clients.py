"""
/api/admin/clients: list, create, update, delete.
"""
from admin import service

from routes.admin._shared import api, body, bp


# Clients
@bp.route("/clients", methods=["GET"])
@api
def clients_list(session, actor):
    return service.list_clients(session)


@bp.route("/clients/source-new", methods=["GET"])
@api
def clients_source_new(session, actor):
    return service.new_source_clients(session)


@bp.route("/clients", methods=["POST"])
@api
def clients_create(session, actor):
    return service.create_client(session, actor, body())


@bp.route("/clients/<int:client_id>", methods=["PUT"])
@api
def clients_update(session, actor, client_id):
    return service.update_client(session, actor, client_id, body())


@bp.route("/clients/<int:client_id>/delete-info", methods=["GET"])
@api
def clients_delete_info(session, actor, client_id):
    return service.client_delete_info(session, client_id)


@bp.route("/clients/<int:client_id>", methods=["DELETE"])
@api
def clients_delete(session, actor, client_id):
    return service.delete_client(session, actor, client_id, body().get("confirm_name"))
