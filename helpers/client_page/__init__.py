"""
The customer page and its API, the same for every customer — a client file (clients/<customer>/<customer>.py) only
calls make_blueprint("<customer>") to get it.

    GET    /app/<customer>/<client_slug>/                          the page
    GET    /app/<customer>/<client_slug>/data                      shipments, containers, status, files (JSON)
    POST   /app/<customer>/<client_slug>/sync                      load this client's shipments from the source DB
    POST   /app/<customer>/<client_slug>/preview                   what Create would type for the selected ones (read-only)
    POST   /app/<customer>/<client_slug>/create                    queue the selected shipments for TMS
    POST   /app/<customer>/<client_slug>/route                     set (or reset) the customer no. / trade lane of the
                                                                   selected shipments (Edit)
    POST   /app/<customer>/<client_slug>/shipments/<id>/files      attach a document (multipart "file" + "doc_type")
    GET    /app/<customer>/<client_slug>/shipments/<id>/files/<fid>   download it
    DELETE /app/<customer>/<client_slug>/shipments/<id>/files/<fid>   remove it
    GET    /app/<customer>/<client_slug>/shipments/<id>/videos/<vid>  the screen recording of a run (webm)

Create does not touch the browser: it queues one job per shipment (helpers/jobs.py) and the
worker (helpers/tms_worker.py) does the rest; the page polls /data for progress.

Modules: blueprint (make_blueprint), page_routes, shipment_routes, file_routes, values.
"""
from helpers.client_page.blueprint import make_blueprint

__all__ = ["make_blueprint"]
