"""
/api/admin/users and their TMS logins.
"""
from admin import service

from routes.admin._shared import api, body, bp


# Users
@bp.route("/users", methods=["GET"])
@api
def users_list(session, actor):
    return service.list_users(session)


@bp.route("/users", methods=["POST"])
@api
def users_create(session, actor):
    return service.create_user(session, actor, body())


@bp.route("/users/<int:user_id>", methods=["PUT"])
@api
def users_update(session, actor, user_id):
    return service.update_user(session, actor, user_id, body())


# TMS credentials (the password is write-only — never returned)
@bp.route("/users/<int:user_id>/tms-credential", methods=["PUT"])
@api
def tms_set(session, actor, user_id):
    return service.set_tms_credential(session, actor, user_id, body())


@bp.route("/users/<int:user_id>/tms-credential", methods=["DELETE"])
@api
def tms_delete(session, actor, user_id):
    return service.delete_tms_credential(session, actor, user_id)
