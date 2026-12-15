"""
Business logic behind /api/admin/*. Every function takes an open SQLAlchemy
session, raises ServiceError(message, status) for anything the caller did wrong,
and commits its own writes. routes/admin/ only translates HTTP <-> this.

Modules: common (ServiceError, input checks), clients, lookups (carriers, goods, addresses), users
(accounts + TMS logins), audit. Everything is re-exported here, so callers keep using `service.<name>`.
"""
from admin.service.common import MIN_PASSWORD_LEN, ROLES, ServiceError
from admin.service.clients import list_lookups, sync_lookups, new_source_clients, display_name, client_dict, list_clients, lane_label, client_delete_info, delete_client, create_client, update_client
from admin.service.lookups import carrier_dict, list_carriers, create_carrier, update_carrier, delete_carrier, goods_dict, list_goods, create_goods, update_goods, delete_goods, address_dict, list_addresses, create_address, update_address, delete_address
from admin.service.users import list_users, create_user, update_user, set_tms_credential, delete_tms_credential
from admin.service.audit import list_audit

__all__ = [
    "MIN_PASSWORD_LEN",
    "ROLES",
    "ServiceError",
    "address_dict",
    "carrier_dict",
    "client_delete_info",
    "client_dict",
    "create_address",
    "create_carrier",
    "create_client",
    "create_goods",
    "create_user",
    "delete_address",
    "delete_carrier",
    "delete_client",
    "delete_goods",
    "delete_tms_credential",
    "display_name",
    "goods_dict",
    "lane_label",
    "list_addresses",
    "list_audit",
    "list_carriers",
    "list_clients",
    "list_goods",
    "list_lookups",
    "list_users",
    "new_source_clients",
    "set_tms_credential",
    "sync_lookups",
    "update_address",
    "update_carrier",
    "update_client",
    "update_goods",
    "update_user",
]
