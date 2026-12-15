"""Entretien préventif : plans par véhicule (km et/ou jours) et échéances."""
import sqlite3
from datetime import date, timedelta

from flask import current_app, g, request

from . import bp
from .. import audit
from .. import permissions as perm
from .. import security as sec
from ..db import get_db
from ..http import ApiError, body, day, num, page_args, page_out, s


def apply_plan_completion(db, r):
    """Quand une intervention liée à un plan est terminée, le plan repart de cette date / ce kilométrage."""
    if not r.get("plan_id") or r["status"] not in ("done", "validated"):
        return
    plan = db.execute("SELECT * FROM maintenance_plans WHERE id = ?", (r["plan_id"],)).fetchone()
    if not plan or (plan["last_done_date"] and r["repair_date"] < plan["last_done_date"]):
        return
    km = r["odometer_km"]
    if km is None:
        km = db.execute("SELECT odometer_km FROM vehicles WHERE id = ?", (r["vehicle_id"],)).fetchone()[0]
    db.execute("UPDATE maintenance_plans SET last_done_km = ?, last_done_date = ? WHERE id = ?",
               (km, r["repair_date"], plan["id"]))


def _state(plan, odometer):
    conf = current_app.config
    rem_km = rem_days = None
    if plan["interval_km"] is not None and plan["last_done_km"] is not None:
        rem_km = plan["last_done_km"] + plan["interval_km"] - odometer
    if plan["interval_days"] is not None and plan["last_done_date"]:
        due = date.fromisoformat(plan["last_done_date"]) + timedelta(days=plan["interval_days"])
        rem_days = (due - date.today()).days
    if (rem_km is not None and rem_km <= 0) or (rem_days is not None and rem_days < 0):
        state = "overdue"
    elif (rem_km is not None and rem_km <= conf["MAINT_SOON_KM"]) or \
         (rem_days is not None and rem_days <= conf["MAINT_SOON_DAYS"]):
        state = "soon"
    else:
        state = "ok"
    return state, rem_km, rem_days


def _plan_out(row):
    state, rem_km, rem_days = _state(row, row["odometer_km"])
    d = {k: row[k] for k in ("id", "vehicle_id", "task", "interval_km", "interval_days", "last_done_km",
                             "last_done_date", "active")}
    d.update(state=state, remaining_km=None if rem_km is None else round(rem_km, 1), remaining_days=rem_days)
    return d


PLAN_SELECT = ("SELECT p.*, v.unit, v.odometer_km, v.depot_id FROM maintenance_plans p "
               "JOIN vehicles v ON v.id = p.vehicle_id")


@bp.get("/vehicles/<int:vid>/plans")
@sec.require("maintenance.view")
def plans_list(vid):
    db = get_db()
    if not perm.scoped_vehicle(db, g.user, g.perms, vid):
        raise ApiError("Véhicule introuvable", 404)
    rows = db.execute(f"{PLAN_SELECT} WHERE p.vehicle_id = ? AND p.active = 1 ORDER BY p.task", (vid,)).fetchall()
    return {"items": [_plan_out(r) for r in rows]}


def _plan_values(d, cur=None):
    v = dict(cur) if cur else {}
    if "task" in d or not cur:
        v["task"] = s(d, "task", 150, True)
    if "interval_km" in d or not cur:
        v["interval_km"] = num(d, "interval_km", minimum=1)
    if "interval_days" in d or not cur:
        v["interval_days"] = num(d, "interval_days", integer=True, minimum=1, maximum=36500)
    if v.get("interval_km") is None and v.get("interval_days") is None:
        raise ApiError("Indiquez un intervalle en kilomètres et/ou en jours.")
    if "last_done_km" in d:
        v["last_done_km"] = num(d, "last_done_km")
    if "last_done_date" in d:
        v["last_done_date"] = day(d, "last_done_date")
    return v


@bp.post("/vehicles/<int:vid>/plans")
@sec.require("maintenance.plan")
def plan_create(vid):
    db = get_db()
    veh = perm.scoped_vehicle(db, g.user, g.perms, vid)
    if not veh:
        raise ApiError("Véhicule introuvable", 404)
    v = _plan_values(body())
    # Point de départ : kilométrage et date actuels, sauf indication contraire.
    last_km = v.get("last_done_km")
    last_date = v.get("last_done_date")
    cur = db.execute(
        "INSERT INTO maintenance_plans (vehicle_id, task, interval_km, interval_days, last_done_km, "
        "last_done_date, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (vid, v["task"], v["interval_km"], v["interval_days"],
         veh["odometer_km"] if last_km is None else last_km,
         date.today().isoformat() if last_date is None else last_date, g.user["id"]))
    audit.log("plan.create", "maintenance_plan", cur.lastrowid, {"vehicle_id": vid, "task": v["task"]})
    return {"id": cur.lastrowid}, 201


@bp.put("/plans/<int:pid>")
@sec.require("maintenance.plan")
def plan_update(pid):
    db = get_db()
    scope, params = perm.vehicle_scope(g.user, g.perms)
    cur = db.execute(f"{PLAN_SELECT} WHERE p.id = ? AND {scope}", [pid] + params).fetchone()
    if not cur:
        raise ApiError("Plan introuvable", 404)
    d = body()
    v = _plan_values(d, dict(cur))
    active = 1 if d.get("active", cur["active"]) in (True, 1, "1", "true") else 0
    changes = audit.diff(dict(cur), {**v, "active": active},
                         ("task", "interval_km", "interval_days", "last_done_km", "last_done_date", "active"))
    if changes:
        db.execute("UPDATE maintenance_plans SET task = ?, interval_km = ?, interval_days = ?, "
                   "last_done_km = ?, last_done_date = ?, active = ? WHERE id = ?",
                   (v["task"], v["interval_km"], v["interval_days"], v["last_done_km"], v["last_done_date"],
                    active, pid))
        audit.log("plan.update", "maintenance_plan", pid, changes)
    return {"ok": True}


@bp.get("/maintenance/due")
@sec.require("maintenance.view")
def maintenance_due():
    """Échéances d'entretien du périmètre de l'utilisateur (par défaut : en retard et à venir)."""
    a, db = request.args, get_db()
    scope, params = perm.vehicle_scope(g.user, g.perms)
    where = [scope, "p.active = 1", "v.status != 'retired'"]
    if a.get("depot_id"):
        where.append("v.depot_id = ?")
        params.append(num(a, "depot_id", integer=True))
    rows = db.execute(f"{PLAN_SELECT} WHERE {' AND '.join(where)}", params).fetchall()
    wanted = a.get("state", "attention")
    if wanted not in ("attention", "overdue", "soon", "ok", "all"):
        raise ApiError("Valeur invalide : state")
    items = []
    for r in rows:
        o = _plan_out(r)
        o["unit"] = r["unit"]
        o["odometer_km"] = r["odometer_km"]
        if wanted == "all" or o["state"] == wanted or (wanted == "attention" and o["state"] != "ok"):
            items.append(o)
    rank = {"overdue": 0, "soon": 1, "ok": 2}
    items.sort(key=lambda o: (rank[o["state"]], o["remaining_days"] if o["remaining_days"] is not None else 9999,
                              o["unit"]))
    page, per, offset = page_args()
    out = page_out(items[offset:offset + per], len(items), page, per)
    out["overdue_total"] = sum(1 for o in items if o["state"] == "overdue")
    return out
