"""
The admin API (/api/admin/*), one module per Admin tab. Routes are registered on the one blueprint in _shared.py
when their module is imported below; routes/__init__.py registers that blueprint.
"""
from routes.admin import clients, dashboard, lookups, mapping, operations, users
from routes.admin._shared import bp

__all__ = ["bp", "clients", "dashboard", "lookups", "mapping", "operations", "users"]
