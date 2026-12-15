"""Interventions (réparations, entretiens, inspections) : saisie, correction, validation."""
import sqlite3
from datetime import date

from flask import g, request

from . import bp
from .maintenance import apply_plan_completion
from .. import audit
from .. import permissions as perm
from .. import security as sec
from ..db import get_db
from ..http import ApiError, body, cents, choice, day, like, money, num, page_args, page_out, s

KINDS = ("repair", "maintenance", "inspection")
STATUSES = ("reported", "planned", "in_progress", "done", "validated")
CREATE_STATUSES = ("planned", "in_progress", "done")
EDIT_STATUSES = ("reported", "planned", "in_progress", "done")
AUDITED = ("kind", "title", "description", "status", "repair_date", "odometer_km", "mechanic_id", "vendor",
           "labor_cents", "parts_cents", "plan_id")

SELECT = (
    "SELECT r.*, v.unit, m.full_name AS mechanic_name, c.full_name AS created_by_name, "
    "(SELECT COUNT(*) FROM attachments a WHERE a.repair_id = r.id) AS attachment_count "
    "FROM repairs r JOIN vehicles v ON v.id = r.vehicle_id "
    "LEFT JOIN users m ON m.id = r.mechanic_id LEFT JOIN users c ON c.id = r.created_by"
)
# Personnel pouvant être assigné à une intervention : rôles autorisés à modifier leurs interventions.
STAFF_SQL = ("SELECT u.id, u.full_name, u.depot_id FROM users u JOIN role_permissions rp "
             "ON rp.role = u.role AND rp.permission = 'repair.edit_own' WHERE u.active = 1")


def can_edit(u, perms, r):
    if r["status"] == "validated":
        return "repair.unlock" in perms
    if "repair.edit_any" in perms:
        return True
    return "repair.edit_own" in perms and r["mechanic_id"] in (None, u["id"])


def can_attach(u, perms, r):
    if can_edit(u, perms, r):
        return True
    return r["status"] == "reported" and r["created_by"] == u["id"]


def present(r, u, perms):
    d = dict(r)
    labor, parts = d.pop("labor_cents"), d.pop("parts_cents")
    if "cost.view_all" in perms or ("cost.view_own" in perms and d["mechanic_id"] == u["id"]):
        d.update(labor_cost=money(labor), parts_cost=money(parts), total_cost=money(labor + parts))
    d["can_edit"] = can_edit(u, perms, r)
    d["can_attach"] = can_attach(u, perms, r)
    d["can_validate"] = r["status"] == "done" and "repair.validate" in perms
    d["can_reopen"] = r["status"] == "validated" and "repair.unlock" in perms
    return d


def fetch(rid):
    scope, params = perm.vehicle_scope(g.user, g.perms)
    return get_db().execute(f"{SELECT} WHERE r.id = ? AND {scope}", [rid] + params).fetchone()


def valid_mechanic(mid):
    if mid is None:
        return None
    row = get_db().execute(STAFF_SQL + " AND u.id = ?", (mid,)).fetchone()
    if not row:
        raise ApiError("Mécanicien invalide")
    return mid


def valid_plan(plan_id, vehicle_id):
    if plan_id is None:
        return None
    ok = get_db().execute("SELECT 1 FROM maintenance_plans WHERE id = ? AND vehicle_id = ? AND active = 1",
                          (plan_id, vehicle_id)).fetchone()
    if not ok:
        raise ApiError("Plan d'entretien invalide pour ce véhicule")
    return plan_id


@bp.get("/staff")
@sec.require("repair.edit_any")
def staff_list():
    sql, params = STAFF_SQL, []
    if g.user["role"] != "admin" and g.user.get("depot_id"):
        sql += " AND (u.depot_id = ? OR u.depot_id IS NULL)"
        params.append(g.user["depot_id"])
    rows = get_db().execute(sql + " ORDER BY u.full_name", params).fetchall()
    return {"items": [{"id": r["id"], "full_name": r["full_name"]} for r in rows]}


def _filters():
    a = request.args
    scope, params = perm.vehicle_scope(g.user, g.perms)
    where = [scope]
    for key, options in (("status", STATUSES), ("kind", KINDS)):
        if a.get(key):
            if a[key] not in options:
                raise ApiError(f"Valeur invalide : {key}")
            where.append(f"r.{key} = ?")
            params.append(a[key])
    for key, col in (("vehicle_id", "r.vehicle_id"), ("mechanic_id", "r.mechanic_id")):
        if a.get(key):
            where.append(f"{col} = ?")
            params.append(num(a, key, integer=True))
    if a.get("from"):
        where.append("r.repair_date >= ?")
        params.append(day(a, "from"))
    if a.get("to"):
        where.append("r.repair_date <= ?")
        params.append(day(a, "to"))
    if a.get("q", "").strip():
        p = like(a["q"].strip())
        where.append("(r.title LIKE ? ESCAPE '\\' OR r.description LIKE ? ESCAPE '\\' OR v.unit LIKE ? ESCAPE '\\')")
        params += [p] * 3
    return " AND ".join(where), params


@bp.get("/repairs")
@sec.require("repair.view")
def repairs_list():
    w, params = _filters()
    db = get_db()
    page, per, offset = page_args()
    total = db.execute(
        f"SELECT COUNT(*) FROM repairs r JOIN vehicles v ON v.id = r.vehicle_id WHERE {w}", params).fetchone()[0]
    rows = db.execute(f"{SELECT} WHERE {w} ORDER BY r.repair_date DESC, r.id DESC LIMIT ? OFFSET ?",
                      params + [per, offset]).fetchall()
    return page_out([present(r, g.user, g.perms) for r in rows], total, page, per)


@bp.get("/vehicles/<int:vid>/repairs")
@sec.require("repair.view", "repair.report", any_of=True)
def vehicle_repairs(vid):
    """Historique d'un véhicule (accessible aussi au chauffeur pour son véhicule assigné)."""
    db = get_db()
    if not perm.scoped_vehicle(db, g.user, g.perms, vid):
        raise ApiError("Véhicule introuvable", 404)
    rows = db.execute(f"{SELECT} WHERE r.vehicle_id = ? ORDER BY r.repair_date DESC, r.id DESC LIMIT 500",
                      (vid,)).fetchall()
    return {"items": [present(r, g.user, g.perms) for r in rows]}


@bp.get("/repairs/<int:rid>")
@sec.require("repair.view", "repair.report", any_of=True)
def repair_detail(rid):
    r = fetch(rid)
    if not r:
        raise ApiError("Intervention introuvable", 404)
    out = present(r, g.user, g.perms)
    if "attachment.view" in g.perms:
        rows = get_db().execute(
            "SELECT a.id, a.kind, a.original_name, a.mime, a.size_bytes, a.created_at, a.uploaded_by, "
            "u.full_name AS uploaded_by_name, (a.thumb_name IS NOT NULL) AS has_thumb FROM attachments a "
            "LEFT JOIN users u ON u.id = a.uploaded_by WHERE a.repair_id = ? ORDER BY a.id", (rid,)).fetchall()
        out["attachments"] = [dict(x) for x in rows]
    return out


@bp.post("/repairs")
@sec.require("repair.create")
def repair_create():
    u, perms, db, d = g.user, g.perms, get_db(), body()
    vid = num(d, "vehicle_id", required=True, integer=True)
    veh = perm.scoped_vehicle(db, u, perms, vid)
    if not veh:
        raise ApiError("Véhicule introuvable", 404)
    labor, parts = cents(d, "labor_cost"), cents(d, "parts_cost")
    if (labor or parts) and "repair.cost_enter" not in perms:
        raise ApiError("Vous n'avez pas le droit de saisir des coûts.", 403, "forbidden")
    plan_id = valid_plan(num(d, "plan_id", integer=True), vid)
    if "repair.edit_any" in perms:
        mechanic = valid_mechanic(num(d, "mechanic_id", integer=True))
    else:
        mechanic = u["id"]
    values = {
        "vehicle_id": vid,
        "kind": "maintenance" if plan_id else choice(d, "kind", KINDS, "repair"),
        "title": s(d, "title", 150, True),
        "description": s(d, "description", 2000),
        "status": choice(d, "status", CREATE_STATUSES, "planned"),
        "repair_date": day(d, "repair_date", default=date.today().isoformat()),
        "odometer_km": num(d, "odometer_km"),
        "mechanic_id": mechanic,
        "vendor": s(d, "vendor", 120),
        "labor_cents": labor, "parts_cents": parts, "plan_id": plan_id,
        "created_by": u["id"],
    }
    cur = db.execute(
        f"INSERT INTO repairs ({','.join(values)}) VALUES ({','.join('?' * len(values))})", list(values.values()))
    apply_plan_completion(db, values)
    audit.log("repair.create", "repair", cur.lastrowid,
              {k: v for k, v in values.items() if v not in (None, "")})
    return {"id": cur.lastrowid}, 201


@bp.post("/repairs/report")
@sec.require("repair.report")
def repair_report():
    u, db, d = g.user, get_db(), body()
    if not u["vehicle_id"]:
        raise ApiError("Aucun véhicule ne vous est assigné.", 409)
    veh = db.execute("SELECT odometer_km FROM vehicles WHERE id = ?", (u["vehicle_id"],)).fetchone()
    cur = db.execute(
        "INSERT INTO repairs (vehicle_id, kind, title, description, status, repair_date, odometer_km, created_by) "
        "VALUES (?, 'repair', ?, ?, 'reported', ?, ?, ?)",
        (u["vehicle_id"], s(d, "title", 150, True), s(d, "description", 2000), date.today().isoformat(),
         veh["odometer_km"], u["id"]))
    audit.log("repair.report", "repair", cur.lastrowid, {"vehicle_id": u["vehicle_id"]})
    return {"id": cur.lastrowid}, 201


@bp.put("/repairs/<int:rid>")
@sec.require("repair.edit_own", "repair.edit_any", any_of=True)
def repair_update(rid):
    u, perms, db, d = g.user, g.perms, get_db(), body()
    r = fetch(rid)
    if not r:
        raise ApiError("Intervention introuvable", 404)
    if not can_edit(u, perms, r):
        msg = ("Intervention validée : seule une personne autorisée peut la modifier."
               if r["status"] == "validated" else "Modification non autorisée sur cette intervention.")
        raise ApiError(msg, 403, "forbidden")
    cur = {k: r[k] for k in AUDITED}
    new = dict(cur)
    if "title" in d:
        new["title"] = s(d, "title", 150, True)
    if "description" in d:
        new["description"] = s(d, "description", 2000)
    if "kind" in d:
        new["kind"] = choice(d, "kind", KINDS, cur["kind"])
    if "status" in d and r["status"] != "validated":
        if d["status"] == "validated":
            raise ApiError("Utilisez l'action « Valider » pour verrouiller une intervention.")
        new["status"] = choice(d, "status", EDIT_STATUSES, cur["status"])
    if "repair_date" in d:
        new["repair_date"] = day(d, "repair_date", True)
    if "odometer_km" in d:
        new["odometer_km"] = num(d, "odometer_km")
    if "vendor" in d:
        new["vendor"] = s(d, "vendor", 120)
    if "plan_id" in d:
        new["plan_id"] = valid_plan(num(d, "plan_id", integer=True), r["vehicle_id"])
        if new["plan_id"]:
            new["kind"] = "maintenance"
    if "repair.edit_any" in perms:
        if "mechanic_id" in d:
            new["mechanic_id"] = valid_mechanic(num(d, "mechanic_id", integer=True))
    elif cur["mechanic_id"] is None:
        new["mechanic_id"] = u["id"]  # le mécanicien prend en charge une intervention non assignée
    if "labor_cost" in d:
        new["labor_cents"] = cents(d, "labor_cost")
    if "parts_cost" in d:
        new["parts_cents"] = cents(d, "parts_cost")
    if (new["labor_cents"], new["parts_cents"]) != (cur["labor_cents"], cur["parts_cents"]) \
            and "repair.cost_enter" not in perms:
        raise ApiError("Vous n'avez pas le droit de modifier les coûts.", 403, "forbidden")

    changes = audit.diff(cur, new, AUDITED)
    if not changes:
        return {"ok": True}
    db.execute(f"UPDATE repairs SET {', '.join(k + ' = ?' for k in AUDITED)}, "
               f"updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?",
               [new[k] for k in AUDITED] + [rid])
    apply_plan_completion(db, {**new, "vehicle_id": r["vehicle_id"]})
    audit.log("repair.update", "repair", rid, changes)
    return {"ok": True}


@bp.post("/repairs/<int:rid>/validate")
@sec.require("repair.validate")
def repair_validate(rid):
    r, db = fetch(rid), get_db()
    if not r:
        raise ApiError("Intervention introuvable", 404)
    if r["status"] != "done":
        raise ApiError("Seule une intervention terminée peut être validée.", 409)
    db.execute("UPDATE repairs SET status = 'validated', validated_by = ?, "
               "validated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now'), "
               "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?", (g.user["id"], rid))
    apply_plan_completion(db, {**dict(r), "status": "validated"})
    audit.log("repair.validate", "repair", rid)
    return {"ok": True}


@bp.post("/repairs/<int:rid>/reopen")
@sec.require("repair.unlock")
def repair_reopen(rid):
    r, db = fetch(rid), get_db()
    if not r:
        raise ApiError("Intervention introuvable", 404)
    if r["status"] != "validated":
        raise ApiError("Cette intervention n'est pas validée.", 409)
    db.execute("UPDATE repairs SET status = 'done', validated_by = NULL, validated_at = NULL, "
               "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?", (rid,))
    audit.log("repair.reopen", "repair", rid)
    return {"ok": True}


@bp.delete("/repairs/<int:rid>")
@sec.require("repair.delete")
def repair_delete(rid):
    from .attachments import delete_files
    r, db = fetch(rid), get_db()
    if not r:
        raise ApiError("Intervention introuvable", 404)
    files = db.execute("SELECT stored_name, thumb_name FROM attachments WHERE repair_id = ?", (rid,)).fetchall()
    snapshot = {k: r[k] for k in AUDITED}
    snapshot.update(vehicle_id=r["vehicle_id"], attachments=len(files))
    db.execute("DELETE FROM attachments WHERE repair_id = ?", (rid,))
    try:
        db.execute("DELETE FROM repairs WHERE id = ?", (rid,))
    except sqlite3.IntegrityError:
        raise ApiError("Suppression impossible.", 409)
    delete_files(files)
    audit.log("repair.delete", "repair", rid, snapshot)
    return {"ok": True}
