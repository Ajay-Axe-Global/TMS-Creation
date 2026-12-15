"""
Admin > Users: accounts, roles, client grants, and each user's TMS login.
"""
from database.models import Client, TmsCredential, User, UserClientAccess
from helpers import audit as audit_svc
from helpers.crypto_utils import encrypt_secret
from helpers.jwt_utils import end_other_sessions, hash_password
from sqlalchemy import func

from admin.service.common import ROLES, ServiceError, _check_password, _clean, _fmt, _need


# ── Users ────────────────────────────────────────────────────────────────────

def _user_dict(session, u: User) -> dict:
    cred = u.tms_credential
    return {
        "id": u.id, "name": u.name, "username": u.username, "role": u.role,
        "is_active": u.is_active, "created_at": _fmt(u.created_at),
        "client_ids": [g.client_id for g in u.grants],
        "grants": [{"client_id": g.client_id, "client_name": g.client.name} for g in u.grants],
        # The password is never returned — only whether one is stored.
        "tms": {"username": cred.tms_username, "status": cred.status,
                "last_login_at": _fmt(cred.last_login_at)} if cred else None,
    }


def list_users(session, include_inactive=True):
    q = session.query(User).order_by(User.name)
    if not include_inactive:
        q = q.filter(User.is_active.is_(True))
    return [_user_dict(session, u) for u in q]


def _set_grants(session, user: User, client_ids):
    wanted = {int(i) for i in (client_ids or [])}
    valid = ({c.id for c in session.query(Client).filter(Client.id.in_(wanted), Client.deleted_at.is_(None))}
             if wanted else set())
    if wanted - valid:
        raise ServiceError("One or more clients do not exist")
    current = {g.client_id: g for g in user.grants}
    for cid, grant in current.items():
        if cid not in wanted:
            user.grants.remove(grant)
    for cid in wanted - set(current):
        user.grants.append(UserClientAccess(client_id=cid))


def create_user(session, actor_id, data):
    username = _need(data.get("username"), "Username")
    if session.query(User).filter(func.lower(User.username) == username.lower()).first():
        raise ServiceError("Username already taken", 409)
    role = data.get("role") or "user"
    if role not in ROLES:
        raise ServiceError("Invalid role")
    u = User(name=_need(data.get("name"), "Name"), username=username, role=role,
             password_hash=hash_password(_check_password(data.get("password"))))
    session.add(u)
    session.flush()
    if role == "user":
        _set_grants(session, u, data.get("client_ids"))
        if _clean(data.get("tms_username")) or data.get("tms_password"):
            _apply_tms_credential(session, actor_id, u, data.get("tms_username"),
                                  data.get("tms_password") or "")
    audit_svc.audit(session, actor_id, "user.create", username, f"role={role}")
    session.commit()
    return _user_dict(session, u)


def update_user(session, actor_id, user_id, data):
    u = session.get(User, user_id)
    if not u:
        raise ServiceError("User not found", 404)
    changes = []
    if "name" in data:
        u.name = _need(data["name"], "Name")
    if "role" in data and data["role"] != u.role:
        if data["role"] not in ROLES:
            raise ServiceError("Invalid role")
        if u.id == actor_id:
            raise ServiceError("You cannot change your own role")
        changes.append(f"role {u.role} -> {data['role']}")
        u.role = data["role"]
        end_other_sessions(u)
    if "is_active" in data and bool(data["is_active"]) != u.is_active:
        if u.id == actor_id:
            raise ServiceError("You cannot deactivate your own account")
        u.is_active = bool(data["is_active"])
        changes.append(f"is_active -> {u.is_active}")
        end_other_sessions(u)
    if data.get("password"):
        u.password_hash = hash_password(_check_password(data["password"]))
        changes.append("password reset")
        end_other_sessions(u)       # the user signs in again with the new password everywhere
    if "client_ids" in data:
        _set_grants(session, u, data["client_ids"] if u.role == "user" else [])
        changes.append("grants updated")
    if u.role == "user" and (_clean(data.get("tms_username")) or data.get("tms_password")):
        _apply_tms_credential(session, actor_id, u, data.get("tms_username") or
                              (u.tms_credential.tms_username if u.tms_credential else ""),
                              data.get("tms_password") or "")
    if changes:
        audit_svc.audit(session, actor_id, "user.update", u.username, "; ".join(changes))
    session.commit()
    return _user_dict(session, u)


# ── TMS credentials ──────────────────────────────────────────────────────────

def _apply_tms_credential(session, actor_id, u: User, username: str, password: str):
    """Create or update u's TMS login (no commit). A blank password on an existing
    credential keeps the stored one."""
    username = _need(username, "TMS username")
    cred = u.tms_credential
    if not cred and not password:
        raise ServiceError("TMS password is required")
    if not cred:
        session.add(TmsCredential(user_id=u.id, tms_username=username,
                                  tms_password_enc=encrypt_secret(password)))
    else:
        changed = username != cred.tms_username or bool(password)
        cred.tms_username = username
        if password:
            cred.tms_password_enc = encrypt_secret(password)
        if changed:
            # A new login invalidates the saved browser session and the old status.
            cred.status = "untested"
            if cred.session:
                session.delete(cred.session)
    audit_svc.audit(session, actor_id, "tms_credential.set", u.username,
                     "password changed" if password else "username only")


def set_tms_credential(session, actor_id, user_id, data):
    u = session.get(User, user_id)
    if not u:
        raise ServiceError("User not found", 404)
    _apply_tms_credential(session, actor_id, u, data.get("tms_username"), data.get("tms_password") or "")
    session.commit()
    return _user_dict(session, u)


def delete_tms_credential(session, actor_id, user_id):
    u = session.get(User, user_id)
    if not u or not u.tms_credential:
        raise ServiceError("No TMS credential stored for this user", 404)
    session.delete(u.tms_credential)
    audit_svc.audit(session, actor_id, "tms_credential.delete", u.username)
    session.commit()
    return _user_dict(session, u)
