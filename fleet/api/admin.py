"""Administration : utilisateurs, rôles et permissions, dépôts, journal d'audit."""
import json
import re
import sqlite3

from flask import g, request
from werkzeug.security import generate_password_hash

from . import bp
from .. import audit
from .. import permissions as perm
from .. import security as sec
from .. import settings
from ..db import get_db
from ..http import ApiError, body, day, like, num, page_args, page_out, s

USERNAME_RE = re.compile(r"[A-Za-z0-9_.@-]{3,60}")
ROLE_RE = re.compile(r"[a-z][a-z0-9_]{2,29}")
USER_COLS = ("u.id, u.username, u.full_name, u.email, u.role, u.depot_id, u.vehicle_id, u.active, "
             "u.totp_enabled, u.last_login_at, u.must_change_password, "
             "(u.locked_until IS NOT NULL AND u.locked_until > strftime('%Y-%m-%dT%H:%M:%SZ','now')) AS locked, "
             "r.label AS role_label, d.name AS depot_name, v.unit AS vehicle_unit")
USER_FROM = ("FROM users u LEFT JOIN roles r ON r.code = u.role LEFT JOIN depots d ON d.id = u.depot_id "
             "LEFT JOIN vehicles v ON v.id = u.vehicle_id")


def _is_admin():
    return g.user["role"] == "admin"


def _role_exists(code):
    return get_db().execute("SELECT 1 FROM roles WHERE code = ?", (code,)).fetchone() is not None


def _active_admins_except(uid):
    return get_db().execute(
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id != ?", (uid,)).fetchone()[0]


def _target(uid):
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if not row:
        raise ApiError("Utilisateur introuvable", 404)
    if row["role"] == "admin" and not _is_admin():
        raise ApiError("Seul un administrateur peut gérer un compte administrateur.", 403, "forbidden")
    return dict(row)


def _check_links(d, role):
    db = get_db()
    depot = num(d, "depot_id", integer=True)
    if depot is not None and not db.execute("SELECT 1 FROM depots WHERE id = ? AND active = 1", (depot,)).fetchone():
        raise ApiError("Dépôt invalide")
    vehicle = num(d, "vehicle_id", integer=True)
    if vehicle is not None and not db.execute("SELECT 1 FROM vehicles WHERE id = ?", (vehicle,)).fetchone():
        raise ApiError("Véhicule introuvable")
    return depot, vehicle


# ------------------------------------------------------------- utilisateurs
@bp.get("/users")
@sec.require("user.manage")
def users_list():
    a, params, where = request.args, [], ["1 = 1"]
    if a.get("q", "").strip():
        p = like(a["q"].strip())
        where.append("(u.username LIKE ? ESCAPE '\\' OR u.full_name LIKE ? ESCAPE '\\' OR u.email LIKE ? ESCAPE '\\')")
        params += [p] * 3
    if a.get("role"):
        where.append("u.role = ?")
        params.append(a["role"])
    if a.get("active") in ("0", "1"):
        where.append("u.active = ?")
        params.append(int(a["active"]))
    w = " AND ".join(where)
    db = get_db()
    page, per, offset = page_args()
    total = db.execute(f"SELECT COUNT(*) FROM users u WHERE {w}", params).fetchone()[0]
    rows = db.execute(f"SELECT {USER_COLS} {USER_FROM} WHERE {w} ORDER BY u.full_name, u.id LIMIT ? OFFSET ?",
                      params + [per, offset]).fetchall()
    return page_out([dict(r) for r in rows], total, page, per)


@bp.post("/users")
@sec.require("user.manage")
def user_create():
    d, db = body(), get_db()
    username = s(d, "username", 60, True)
    if not USERNAME_RE.fullmatch(username):
        raise ApiError("Identifiant : 3 à 60 caractères (lettres, chiffres, . _ - @).")
    role = s(d, "role", 30, True)
    if not _role_exists(role):
        raise ApiError("Rôle invalide")
    if role == "admin" and not _is_admin():
        raise ApiError("Seul un administrateur peut créer un administrateur.", 403, "forbidden")
    depot, vehicle = _check_links(d, role)
    pw = str(d.get("password") or "")
    generated = not pw
    if generated:
        pw = sec.generate_temp_password()
    else:
        problem = sec.validate_password(pw, username)
        if problem:
            raise ApiError(problem)
    try:
        cur = db.execute(
            "INSERT INTO users (username, full_name, email, role, password_hash, depot_id, vehicle_id, "
            "must_change_password, password_changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (username, s(d, "full_name", 100, True), s(d, "email", 150), role, generate_password_hash(pw),
             depot, vehicle, sec.now_iso()))
    except sqlite3.IntegrityError:
        raise ApiError("Cet identifiant existe déjà.", 409)
    audit.log("user.create", "user", cur.lastrowid, {"username": username, "role": role})
    out = {"id": cur.lastrowid}
    if generated:
        out["temporary_password"] = pw
    return out, 201


@bp.put("/users/<int:uid>")
@sec.require("user.manage")
def user_update(uid):
    d, db, cur = body(), get_db(), _target(uid)
    new = dict(cur)
    if "full_name" in d:
        new["full_name"] = s(d, "full_name", 100, True)
    if "email" in d:
        new["email"] = s(d, "email", 150)
    if "role" in d:
        new["role"] = s(d, "role", 30, True)
        if not _role_exists(new["role"]):
            raise ApiError("Rôle invalide")
        if new["role"] == "admin" and not _is_admin():
            raise ApiError("Seul un administrateur peut attribuer le rôle administrateur.", 403, "forbidden")
    if "depot_id" in d or "vehicle_id" in d:
        depot, vehicle = _check_links(d, new["role"])
        if "depot_id" in d:
            new["depot_id"] = depot
        if "vehicle_id" in d:
            new["vehicle_id"] = vehicle
    if "active" in d:
        new["active"] = 1 if d["active"] in (True, 1, "1", "true") else 0
    if uid == g.user["id"] and (new["role"] != cur["role"] or not new["active"]):
        raise ApiError("Vous ne pouvez pas modifier votre propre rôle ni désactiver votre compte.", 409)
    if cur["role"] == "admin" and cur["active"] and (new["role"] != "admin" or not new["active"]) \
            and _active_admins_except(uid) == 0:
        raise ApiError("Il doit rester au moins un administrateur actif.", 409)
    fields = ("full_name", "email", "role", "depot_id", "vehicle_id", "active")
    changes = audit.diff(cur, new, fields)
    if not changes:
        return {"ok": True}
    bump = ", session_version = session_version + 1" if ("role" in changes or "active" in changes) else ""
    db.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in fields)}{bump} WHERE id = ?",
               [new[k] for k in fields] + [uid])
    audit.log("user.update", "user", uid, changes)
    return {"ok": True}


@bp.post("/users/<int:uid>/reset-password")
@sec.require("user.manage")
def user_reset_password(uid):
    cur = _target(uid)
    if uid == g.user["id"]:
        raise ApiError("Utilisez « Changer mon mot de passe » pour votre propre compte.", 409)
    pw = sec.generate_temp_password()
    get_db().execute(
        "UPDATE users SET password_hash = ?, must_change_password = 1, failed_attempts = 0, locked_until = NULL, "
        "session_version = session_version + 1, password_changed_at = ? WHERE id = ?",
        (generate_password_hash(pw), sec.now_iso(), uid))
    audit.log("user.reset_password", "user", uid, {"username": cur["username"]})
    return {"temporary_password": pw}


@bp.post("/users/<int:uid>/unlock")
@sec.require("user.manage")
def user_unlock(uid):
    cur = _target(uid)
    get_db().execute("UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?", (uid,))
    audit.log("user.unlock", "user", uid, {"username": cur["username"]})
    return {"ok": True}


@bp.post("/users/<int:uid>/reset-2fa")
@sec.require("user.manage")
def user_reset_2fa(uid):
    cur = _target(uid)
    get_db().execute(
        "UPDATE users SET totp_enabled = 0, totp_secret = NULL, totp_last_step = NULL, "
        "session_version = session_version + 1 WHERE id = ?", (uid,))
    audit.log("user.reset_2fa", "user", uid, {"username": cur["username"]})
    return {"ok": True}


# -------------------------------------------------------------------- rôles
def _role_out(db, r):
    perms = [x[0] for x in db.execute(
        "SELECT permission FROM role_permissions WHERE role = ? ORDER BY permission", (r["code"],))]
    users = db.execute("SELECT COUNT(*) FROM users WHERE role = ?", (r["code"],)).fetchone()[0]
    return {"code": r["code"], "label": r["label"], "is_system": bool(r["is_system"]), "user_count": users,
            "permissions": perm.ALL if r["code"] == "admin" else perms}


@bp.get("/roles")
@sec.require("user.manage", "role.manage", any_of=True)
def roles_list():
    db = get_db()
    roles = db.execute("SELECT * FROM roles ORDER BY is_system DESC, label").fetchall()
    return {"items": [_role_out(db, r) for r in roles],
            "catalog": [{"code": c, "group": grp, "label": label} for c, grp, label in perm.CATALOG]}


def _clean_permissions(d):
    wanted = d.get("permissions")
    if not isinstance(wanted, list):
        raise ApiError("Champ requis : permissions (liste)")
    unknown = [p for p in wanted if p not in perm.ALL]
    if unknown:
        raise ApiError("Permission inconnue : " + ", ".join(map(str, unknown[:3])))
    if not _is_admin():
        extra = [p for p in wanted if p not in g.perms]
        if extra:
            raise ApiError("Vous ne pouvez accorder que des permissions que vous possédez.", 403, "forbidden")
    return sorted(set(wanted))


def _set_permissions(db, code, wanted):
    db.execute("DELETE FROM role_permissions WHERE role = ?", (code,))
    db.executemany("INSERT INTO role_permissions (role, permission) VALUES (?, ?)", [(code, p) for p in wanted])


@bp.post("/roles")
@sec.require("role.manage")
def role_create():
    d, db = body(), get_db()
    code = s(d, "code", 30, True)
    if not ROLE_RE.fullmatch(code):
        raise ApiError("Code du rôle : 3 à 30 caractères (minuscules, chiffres, _), commençant par une lettre.")
    wanted = _clean_permissions(d)
    try:
        db.execute("INSERT INTO roles (code, label, is_system) VALUES (?, ?, 0)", (code, s(d, "label", 80, True)))
    except sqlite3.IntegrityError:
        raise ApiError("Ce rôle existe déjà.", 409)
    _set_permissions(db, code, wanted)
    audit.log("role.create", "role", code, {"permissions": wanted})
    return {"code": code}, 201


@bp.put("/roles/<code>")
@sec.require("role.manage")
def role_update(code):
    d, db = body(), get_db()
    role = db.execute("SELECT * FROM roles WHERE code = ?", (code,)).fetchone()
    if not role:
        raise ApiError("Rôle introuvable", 404)
    if code == "admin":
        raise ApiError("Le rôle administrateur possède toujours toutes les permissions.", 409)
    if code == g.user["role"] and not _is_admin():
        raise ApiError("Vous ne pouvez pas modifier votre propre rôle.", 403, "forbidden")
    old = {x[0] for x in db.execute("SELECT permission FROM role_permissions WHERE role = ?", (code,))}
    wanted = _clean_permissions(d)
    if not _is_admin() and (old - set(wanted)) - g.perms:
        raise ApiError("Vous ne pouvez pas retirer des permissions que vous ne possédez pas.", 403, "forbidden")
    label = s(d, "label", 80) or role["label"]
    db.execute("UPDATE roles SET label = ? WHERE code = ?", (label, code))
    _set_permissions(db, code, wanted)
    audit.log("role.update", "role", code, {"added": sorted(set(wanted) - old), "removed": sorted(old - set(wanted))})
    return {"ok": True}


@bp.delete("/roles/<code>")
@sec.require("role.manage")
def role_delete(code):
    db = get_db()
    role = db.execute("SELECT * FROM roles WHERE code = ?", (code,)).fetchone()
    if not role:
        raise ApiError("Rôle introuvable", 404)
    if role["is_system"]:
        raise ApiError("Les rôles système ne peuvent pas être supprimés.", 409)
    if db.execute("SELECT 1 FROM users WHERE role = ?", (code,)).fetchone():
        raise ApiError("Ce rôle est encore attribué à des utilisateurs.", 409)
    db.execute("DELETE FROM roles WHERE code = ?", (code,))
    audit.log("role.delete", "role", code)
    return {"ok": True}


# ------------------------------------------------------------------- dépôts
@bp.get("/depots")
@sec.require("vehicle.view", "vehicle.create", "vehicle.edit", "user.manage", "depot.manage", "report.view",
             any_of=True)
def depots_list():
    sql = "SELECT d.*, (SELECT COUNT(*) FROM vehicles v WHERE v.depot_id = d.id) AS vehicle_count FROM depots d"
    if "depot.manage" not in g.perms:
        sql += " WHERE d.active = 1"
    return {"items": [dict(r) for r in get_db().execute(sql + " ORDER BY d.name")]}


@bp.post("/depots")
@sec.require("depot.manage")
def depot_create():
    try:
        cur = get_db().execute("INSERT INTO depots (name) VALUES (?)", (s(body(), "name", 100, True),))
    except sqlite3.IntegrityError:
        raise ApiError("Ce dépôt existe déjà.", 409)
    audit.log("depot.create", "depot", cur.lastrowid)
    return {"id": cur.lastrowid}, 201


@bp.put("/depots/<int:did>")
@sec.require("depot.manage")
def depot_update(did):
    d, db = body(), get_db()
    cur = db.execute("SELECT * FROM depots WHERE id = ?", (did,)).fetchone()
    if not cur:
        raise ApiError("Dépôt introuvable", 404)
    name = s(d, "name", 100) or cur["name"]
    active = 1 if d.get("active", cur["active"]) in (True, 1, "1", "true") else 0
    try:
        db.execute("UPDATE depots SET name = ?, active = ? WHERE id = ?", (name, active, did))
    except sqlite3.IntegrityError:
        raise ApiError("Ce nom de dépôt existe déjà.", 409)
    audit.log("depot.update", "depot", did, audit.diff(dict(cur), {"name": name, "active": active}, ("name", "active")))
    return {"ok": True}


# ------------------------------------------------------------- sécurité (2FA)
@bp.get("/settings/security")
@sec.require("user.manage")
def security_settings():
    """Quels rôles doivent s'inscrire à la 2FA. Par défaut : aucun (la 2FA
    reste volontaire). Si REQUIRE_2FA_ROLES est définie dans l'environnement,
    elle l'emporte et l'interface l'indique."""
    db = get_db()
    roles = [{"code": r["code"], "label": r["label"]}
             for r in db.execute("SELECT code, label FROM roles WHERE is_system = 1 ORDER BY label")]
    env_roles = sorted(settings.env_2fa_roles())
    stored = settings.get_setting(db, settings.REQUIRE_2FA_KEY, [])
    return {"require_2fa_roles": env_roles or stored, "stored_roles": stored,
            "env_override": bool(env_roles), "env_roles": env_roles, "roles": roles}


@bp.put("/settings/security")
@sec.require("user.manage")
def security_settings_update():
    d, db = body(), get_db()
    wanted = d.get("require_2fa_roles")
    if not isinstance(wanted, list):
        raise ApiError("Champ requis : require_2fa_roles (liste)")
    known = {r[0] for r in db.execute("SELECT code FROM roles")}
    unknown = [r for r in wanted if r not in known]
    if unknown:
        raise ApiError("Rôle inconnu : " + ", ".join(map(str, unknown[:3])))
    wanted = sorted(set(wanted))
    settings.set_setting(db, settings.REQUIRE_2FA_KEY, wanted)
    audit.log("settings.2fa_update", "settings", "require_2fa_roles", {"roles": wanted})
    return {"require_2fa_roles": wanted, "env_override": bool(settings.env_2fa_roles())}


# -------------------------------------------------------------------- audit
@bp.get("/audit")
@sec.require("audit.view")
def audit_list():
    a, params, where = request.args, [], ["1 = 1"]
    if a.get("user_id"):
        where.append("user_id = ?")
        params.append(num(a, "user_id", integer=True))
    if a.get("action"):
        where.append("action LIKE ? ESCAPE '\\'")
        params.append(like(a["action"].strip())[1:])  # préfixe : "repair." trouve repair.create, etc.
    if a.get("entity"):
        where.append("entity = ?")
        params.append(a["entity"])
    if a.get("entity_id"):
        where.append("entity_id = ?")
        params.append(a["entity_id"])
    if a.get("from"):
        where.append("ts >= ?")
        params.append(day(a, "from") + "T00:00:00Z")
    if a.get("to"):
        where.append("ts <= ?")
        params.append(day(a, "to") + "T23:59:59Z")
    w = " AND ".join(where)
    db = get_db()
    page, per, offset = page_args()
    total = db.execute(f"SELECT COUNT(*) FROM audit_log WHERE {w}", params).fetchone()[0]
    rows = db.execute(f"SELECT * FROM audit_log WHERE {w} ORDER BY id DESC LIMIT ? OFFSET ?",
                      params + [per, offset]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        try:
            d["detail"] = json.loads(d["detail"]) if d["detail"] else None
        except ValueError:
            pass
        items.append(d)
    return page_out(items, total, page, per)
