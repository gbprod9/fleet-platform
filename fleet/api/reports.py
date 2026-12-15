"""Tableau de bord, rapports de coûts et exports CSV."""
import csv
import io

from flask import Response, g, request

from . import bp
from .maintenance import PLAN_SELECT, _plan_out
from .. import audit
from .. import permissions as perm
from .. import security as sec
from ..db import get_db
from ..http import ApiError, choice, day, money, num, page_args, page_out


def _cost_filters():
    a = request.args
    scope, params = perm.vehicle_scope(g.user, g.perms)
    where = [scope]
    if a.get("from"):
        where.append("r.repair_date >= ?")
        params.append(day(a, "from"))
    if a.get("to"):
        where.append("r.repair_date <= ?")
        params.append(day(a, "to"))
    if a.get("depot_id"):
        where.append("v.depot_id = ?")
        params.append(num(a, "depot_id", integer=True))
    if a.get("kind"):
        where.append("r.kind = ?")
        params.append(choice(a, "kind", ("repair", "maintenance", "inspection")))
    return " AND ".join(where), params


@bp.get("/reports/summary")
@sec.require("report.view")
def summary():
    db = get_db()
    scope, params = perm.vehicle_scope(g.user, g.perms)
    by_status = {r["status"]: r["n"] for r in db.execute(
        f"SELECT v.status, COUNT(*) AS n FROM vehicles v WHERE {scope} GROUP BY v.status", params)}
    repairs = {r["status"]: r["n"] for r in db.execute(
        f"SELECT r.status, COUNT(*) AS n FROM repairs r JOIN vehicles v ON v.id = r.vehicle_id "
        f"WHERE {scope} AND r.status != 'validated' GROUP BY r.status", params)}
    plans = db.execute(f"{PLAN_SELECT} WHERE {scope} AND p.active = 1 AND v.status != 'retired'", params).fetchall()
    states = [_plan_out(p)["state"] for p in plans]
    return {
        "vehicles": {"total": sum(by_status.values()), **by_status},
        "open_repairs": {"total": sum(v for k, v in repairs.items() if k != "done"), **repairs},
        "awaiting_validation": repairs.get("done", 0),
        "maintenance": {"overdue": states.count("overdue"), "soon": states.count("soon")},
    }


@bp.get("/reports/costs")
@sec.require("report.view", "cost.view_all")
def costs():
    db = get_db()
    w, params = _cost_filters()
    base = "FROM repairs r JOIN vehicles v ON v.id = r.vehicle_id"
    t = db.execute(
        f"SELECT COUNT(*) AS n, COALESCE(SUM(r.labor_cents),0) AS labor, COALESCE(SUM(r.parts_cents),0) AS parts "
        f"{base} WHERE {w}", params).fetchone()
    page, per, offset = page_args()
    total_vehicles = db.execute(
        f"SELECT COUNT(DISTINCT r.vehicle_id) {base} WHERE {w}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT v.id, v.unit, v.kind, v.make, v.model, v.odometer_km, COUNT(r.id) AS repair_count, "
        f"SUM(r.labor_cents) AS labor, SUM(r.parts_cents) AS parts, SUM(r.labor_cents + r.parts_cents) AS total "
        f"{base} WHERE {w} GROUP BY v.id ORDER BY total DESC, v.unit LIMIT ? OFFSET ?",
        params + [per, offset]).fetchall()
    workers = db.execute(
        f"SELECT CASE WHEN r.mechanic_id IS NOT NULL THEN u.full_name "
        f"WHEN r.vendor IS NOT NULL AND r.vendor != '' THEN r.vendor || ' (externe)' "
        f"ELSE 'Non assigné' END AS worker, COUNT(*) AS repair_count, SUM(r.labor_cents) AS labor, "
        f"SUM(r.parts_cents) AS parts, SUM(r.labor_cents + r.parts_cents) AS total "
        f"{base} LEFT JOIN users u ON u.id = r.mechanic_id WHERE {w} GROUP BY worker "
        f"ORDER BY total DESC LIMIT 100", params).fetchall()
    months = db.execute(
        f"SELECT substr(r.repair_date, 1, 7) AS month, COUNT(*) AS repair_count, "
        f"SUM(r.labor_cents + r.parts_cents) AS total {base} WHERE {w} GROUP BY month "
        f"ORDER BY month DESC LIMIT 36", params).fetchall()
    kinds = db.execute(
        f"SELECT r.kind, COUNT(*) AS repair_count, SUM(r.labor_cents + r.parts_cents) AS total "
        f"{base} WHERE {w} GROUP BY r.kind", params).fetchall()

    def fix(r):
        d = dict(r)
        for k in ("labor", "parts", "total"):
            if k in d:
                d[k] = money(d[k])
        return d

    out = page_out([fix(r) for r in rows], total_vehicles, page, per)
    out["by_vehicle"] = out.pop("items")
    out.update(
        totals={"repair_count": t["n"], "labor": money(t["labor"]), "parts": money(t["parts"]),
                "total": money(t["labor"] + t["parts"])},
        by_worker=[fix(r) for r in workers],
        by_month=[fix(r) for r in reversed(months)],
        by_kind=[fix(r) for r in kinds],
    )
    return out


def _safe(v):
    """Neutralise l'injection de formules dans Excel / LibreOffice."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@bp.get("/reports/export/repairs.csv")
@sec.require("report.export", "cost.view_all")
def export_repairs():
    db = get_db()
    w, params = _cost_filters()
    rows = db.execute(
        f"SELECT r.id, r.repair_date, v.unit, r.kind, r.title, r.status, r.odometer_km, "
        f"COALESCE(m.full_name, r.vendor, '') AS performed_by, r.labor_cents, r.parts_cents "
        f"FROM repairs r JOIN vehicles v ON v.id = r.vehicle_id LEFT JOIN users m ON m.id = r.mechanic_id "
        f"WHERE {w} ORDER BY r.repair_date DESC, r.id DESC LIMIT 200000", params).fetchall()
    audit.log("report.export", "repairs", None, {"rows": len(rows), "filters": dict(request.args)})
    get_db().commit()

    buf = io.StringIO()
    out = csv.writer(buf, delimiter=";")
    out.writerow(["id", "date", "unite", "type", "titre", "statut", "kilometrage", "execute_par",
                  "main_oeuvre", "pieces", "total"])
    for r in rows:
        out.writerow([r["id"], r["repair_date"], _safe(r["unit"]), r["kind"], _safe(r["title"]), r["status"],
                      "" if r["odometer_km"] is None else r["odometer_km"], _safe(r["performed_by"]),
                      f"{r['labor_cents'] / 100:.2f}".replace(".", ","),
                      f"{r['parts_cents'] / 100:.2f}".replace(".", ","),
                      f"{(r['labor_cents'] + r['parts_cents']) / 100:.2f}".replace(".", ",")])
    resp = Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8")
    resp.headers["Content-Disposition"] = 'attachment; filename="interventions.csv"'
    return resp
