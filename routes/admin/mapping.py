"""
/api/admin/mapping and /api/admin/clients/<id>/mapping: the field-mapping editor.
"""
from admin import mapping

from routes.admin._shared import api, body, bp


# Field mapping (engine/): the dropdown catalogue, and one client's template — draft, publish, copy from another client
@bp.route("/mapping/catalog", methods=["GET"])
@api
def mapping_catalog(session, actor):
    return mapping.catalog_payload()


@bp.route("/clients/<int:client_id>/mapping", methods=["GET"])
@api
def mapping_state(session, actor, client_id):
    return mapping.state(session, client_id)


@bp.route("/clients/<int:client_id>/mapping", methods=["PUT"])
@api
def mapping_save(session, actor, client_id):
    return mapping.save_draft(session, actor, client_id, body())


@bp.route("/clients/<int:client_id>/mapping/publish", methods=["POST"])
@api
def mapping_publish(session, actor, client_id):
    return mapping.publish(session, actor, client_id)


@bp.route("/clients/<int:client_id>/mapping/unpublish", methods=["POST"])
@api
def mapping_unpublish(session, actor, client_id):
    return mapping.unpublish(session, actor, client_id)


@bp.route("/clients/<int:client_id>/mapping/restore", methods=["POST"])
@api
def mapping_restore(session, actor, client_id):
    return mapping.restore(session, actor, client_id, body())


@bp.route("/clients/<int:client_id>/mapping/copy", methods=["POST"])
@api
def mapping_copy(session, actor, client_id):
    return mapping.copy_from(session, actor, client_id, body())


@bp.route("/clients/<int:client_id>/mapping/starter", methods=["POST"])
@api
def mapping_starter(session, actor, client_id):
    return mapping.load_starter(session, actor, client_id)


@bp.route("/clients/<int:client_id>/mapping/preview", methods=["POST"])
@api
def mapping_preview(session, actor, client_id):
    return mapping.preview(session, actor, client_id, body())
