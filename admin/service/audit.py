"""
Admin > Audit: the audit trail.
"""
from database.models import AuditLog

from admin.service.common import _fmt


# ── Audit ────────────────────────────────────────────────────────────────────

def list_audit(session, limit=200):
    rows = session.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    return [{"id": r.id, "actor": r.actor.username if r.actor else None, "action": r.action,
             "target": r.target, "detail": r.detail, "created_at": _fmt(r.created_at)} for r in rows]
