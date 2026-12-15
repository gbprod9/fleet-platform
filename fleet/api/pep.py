"""Inspections PEP (programme d'entretien preventif / verification mecanique
SAAQ) : listes de controle remplissables dans l'application, une par
categorie de vehicule. Le modele servi vient de la table pep_templates
(voir fleet.pep_templates) ; le resultat global est calcule : "a_corriger"
des qu'un point est non conforme, sinon "conforme". Les photos jointes a
une inspection passent par le meme pipeline que les photos d'intervention
(reencodage JPEG, miniature, EXIF retire).
"""
import hashlib
import os
import secrets
from datetime import date

from flask import current_app, g, request

from . import bp
from .attachments import MAX_PER_REPAIR, _clean_name, _path, _process_image, _write, delete_files
from .repairs import valid_mechanic
from .. import audit
from .. import pep_templates as pep
from .. import permissions as perm
from .. import security as sec
from ..db import get_db
from ..http import ApiError, body, choice, day, like, num, page_args, page_out, s

CATEGORIES = tuple(pep.CATEGORIES)

SELECT = (
    "SELECT p.*, v.unit, m.full_name AS mechanic_name, "
    "(SELECT COUNT(*) FROM pep_items i WHERE i.inspection_id = p.id) AS item_count, "
    "(SELECT COUNT(*) FROM pep_items i WHERE i.inspection_id = p.id AND i.status = 'non_conforme') "
    "AS non_conforme_count "
    "FROM pep_inspections p JOIN vehicles v ON v.id = p.vehicle_id "
    "LEFT JOIN users m ON m.id = p.mechanic_id"
)


def _scope_vehicle(db, vid):
    row = perm.scoped_vehicle(db, g.user, g.perms, vid)
    if not row:
        raise ApiError("Véhicule introuvable", 404)
    return row


def _fetch(iid):
    scope, params = perm.vehicle_scope(g.user, g.perms)
    row = get_db().execute(f"{SELECT} WHERE p.id = ? AND {scope}", [iid] + params).fetchone()
    if not row:
        raise ApiError("Inspection introuvable", 404)
    return row


def _items(db, iid):
    rows = db.execute(
        "SELECT t.section, t.position, t.label, t.id AS template_id, i.status, i.note "
        "FROM pep_templates t LEFT JOIN pep_items i "
        "ON i.template_id = t.id AND i.inspection_id = ? "
        "WHERE t.category = (SELECT category FROM pep_inspections WHERE id = ?) "
        "ORDER BY t.section, t.position", (iid, iid)).fetchall()
    sections, seen = [], {}
    for r in rows:
        if r["section"] not in seen:
            seen[r["section"]] = {"section": r["section"], "items": []}
            sections.append(seen[r["section"]])
        seen[r["section"]]["items"].append(
            {"template_id": r["template_id"], "label": r["label"], "position": r["position"],
             "status": r["status"] or "conforme", "note": r["note"]})
    return sections


def _attachments(db, iid):
    rows = db.execute(
        "SELECT a.id, a.kind, a.original_name, a.mime, a.size_bytes, a.created_at, a.uploaded_by, "
        "u.full_name AS uploaded_by_name, (a.thumb_name IS NOT NULL) AS has_thumb FROM attachments a "
        "LEFT JOIN users u ON u.id = a.uploaded_by WHERE a.inspection_id = ? ORDER BY a.id", (iid,)).fetchall()
    return [dict(x) for x in rows]


def _present(db, row):
    d = dict(row)
    d["sections"] = _items(db, row["id"])
    d["attachments"] = _attachments(db, row["id"])
    return d


def _parse_items(db, d, category):
    """Valide les points fournis ; les points du modele non mentionnes
    restent "conforme". Retourne la liste complete (template_id, status, note)."""
    wanted = d.get("items")
    if wanted is None:
        wanted = []
    if not isinstance(wanted, list):
        raise ApiError("Champ invalide : items (liste)")
    valid = {r["id"]: r["section"] for r in db.execute(
        "SELECT id, section FROM pep_templates WHERE category = ?", (category,))}
    seen = {}
    for entry in wanted:
        if not isinstance(entry, dict):
            raise ApiError("Point d'inspection invalide")
        tid = num(entry, "template_id", required=True, integer=True)
        if tid not in valid:
            raise ApiError("Point d'inspection invalide pour cette catégorie")
        status = choice(entry, "status", pep.ITEM_STATUSES, "conforme")
        note = s(entry, "note", 500)
        seen[tid] = (status, note)
    return [(tid, *seen.get(tid, ("conforme", None))) for tid in sorted(valid)]


def _save_items(db, iid, items):
    db.execute("DELETE FROM pep_items WHERE inspection_id = ?", (iid,))
    db.executemany("INSERT INTO pep_items (inspection_id, template_id, status, note) VALUES (?, ?, ?, ?)",
                   [(iid, tid, status, note) for tid, status, note in items])
    return pep.compute_result([{"status": st} for _, st, _ in items])


@bp.get("/pep/templates")
@sec.require("pep.view", "pep.create", any_of=True)
def pep_templates():
    category = request.args.get("category")
    db = get_db()
    if not category:
        out = []
        for code, label in pep.CATEGORIES.items():
            n = db.execute("SELECT COUNT(*) FROM pep_templates WHERE category = ?", (code,)).fetchone()[0]
            out.append({"code": code, "label": label, "item_count": n})
        return {"categories": out}
    if category not in pep.CATEGORIES:
        raise ApiError("Catégorie invalide")
    return {"category": category, "label": pep.CATEGORIES[category],
            "sections": pep.template_rows(db, category)}


@bp.get("/pep")
@sec.require("pep.view")
def pep_list():
    a, params = request.args, []
    scope, params = perm.vehicle_scope(g.user, g.perms)
    where = [scope]
    if a.get("vehicle_id"):
        where.append("p.vehicle_id = ?")
        params.append(num(a, "vehicle_id", integer=True))
    if a.get("category"):
        if a["category"] not in pep.CATEGORIES:
            raise ApiError("Catégorie invalide")
        where.append("p.category = ?")
        params.append(a["category"])
    if a.get("result"):
        if a["result"] not in pep.RESULTS:
            raise ApiError("Résultat invalide")
        where.append("p.result = ?")
        params.append(a["result"])
    for key in ("from", "to"):
        if a.get(key):
            where.append(f"p.inspection_date {'>=' if key == 'from' else '<='} ?")
            params.append(day(a, key))
    if a.get("q", "").strip():
        where.append("v.unit LIKE ? ESCAPE '\\'")
        params.append(like(a["q"].strip()))
    w = " AND ".join(where)
    db = get_db()
    page, per, offset = page_args()
    total = db.execute(
        f"SELECT COUNT(*) FROM pep_inspections p JOIN vehicles v ON v.id = p.vehicle_id WHERE {w}",
        params).fetchone()[0]
    rows = db.execute(f"{SELECT} WHERE {w} ORDER BY p.inspection_date DESC, p.id DESC LIMIT ? OFFSET ?",
                      params + [per, offset]).fetchall()
    return page_out([dict(r) for r in rows], total, page, per)


@bp.get("/vehicles/<int:vid>/pep")
@sec.require("pep.view")
def pep_vehicle_list(vid):
    _scope_vehicle(get_db(), vid)
    rows = get_db().execute(f"{SELECT} WHERE p.vehicle_id = ? ORDER BY p.inspection_date DESC, p.id DESC",
                            (vid,)).fetchall()
    return {"items": [dict(r) for r in rows]}


@bp.post("/vehicles/<int:vid>/pep")
@sec.require("pep.create")
def pep_create(vid):
    u, db, d = g.user, get_db(), body()
    veh = _scope_vehicle(db, vid)
    category = choice(d, "category", CATEGORIES, pep.KIND_TO_CATEGORY.get(veh["kind"], "autre"))
    if "repair.edit_any" in g.perms:
        mechanic = valid_mechanic(num(d, "mechanic_id", integer=True))
    else:
        mechanic = u["id"]
    items = _parse_items(db, d, category)
    result = pep.compute_result([{"status": st} for _, st, _ in items])
    cur = db.execute(
        "INSERT INTO pep_inspections (vehicle_id, category, inspection_date, odometer_km, hours, "
        "mechanic_id, result, notes, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (vid, category, day(d, "inspection_date", default=date.today().isoformat()),
         num(d, "odometer_km"), num(d, "hours"), mechanic, result, s(d, "notes", 2000), u["id"]))
    _save_items(db, cur.lastrowid, items)
    audit.log("pep.create", "pep_inspection", cur.lastrowid,
              {"vehicle_id": vid, "category": category, "result": result})
    return {"id": cur.lastrowid, "result": result}, 201


@bp.get("/pep/<int:iid>")
@sec.require("pep.view")
def pep_detail(iid):
    return _present(get_db(), _fetch(iid))


@bp.put("/pep/<int:iid>")
@sec.require("pep.create")
def pep_update(iid):
    u, db, d = g.user, get_db(), body()
    cur = _fetch(iid)
    new = dict(cur)
    if "inspection_date" in d:
        new["inspection_date"] = day(d, "inspection_date", True)
    if "odometer_km" in d:
        new["odometer_km"] = num(d, "odometer_km")
    if "hours" in d:
        new["hours"] = num(d, "hours")
    if "notes" in d:
        new["notes"] = s(d, "notes", 2000)
    if "mechanic_id" in d and "repair.edit_any" in g.perms:
        new["mechanic_id"] = valid_mechanic(num(d, "mechanic_id", integer=True))
    items = _parse_items(db, d, cur["category"]) if "items" in d else None
    if items is not None:
        new["result"] = _save_items(db, iid, items)
    db.execute("UPDATE pep_inspections SET inspection_date = ?, odometer_km = ?, hours = ?, mechanic_id = ?, "
               "result = ?, notes = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?",
               (new["inspection_date"], new["odometer_km"], new["hours"], new["mechanic_id"],
                new["result"], new["notes"], iid))
    audit.log("pep.update", "pep_inspection", iid,
              {"result": new["result"], "items": len(items) if items is not None else None})
    return {"ok": True, "result": new["result"]}


@bp.post("/pep/<int:iid>/attachments")
@sec.require("attachment.upload_photo", "pep.create")
def pep_upload(iid):
    u, db = g.user, get_db()
    row = _fetch(iid)
    sec.ip_limit(f"upload:{u['id']}", 120, 600)
    f = request.files.get("file")
    if not f:
        raise ApiError("Aucun fichier reçu.")
    limit = current_app.config["MAX_UPLOAD_MB"] * 1024 * 1024
    data = f.read(limit + 1)
    if len(data) > limit:
        raise ApiError(f"Fichier trop volumineux ({current_app.config['MAX_UPLOAD_MB']} Mo maximum).", 413)
    if not data:
        raise ApiError("Fichier vide.")
    if db.execute("SELECT COUNT(*) FROM attachments WHERE inspection_id = ?", (iid,)).fetchone()[0] >= MAX_PER_REPAIR:
        raise ApiError(f"Limite de {MAX_PER_REPAIR} fichiers par inspection atteinte.", 409)
    payload, thumb = _process_image(data)
    token = secrets.token_hex(16)
    stored, thumb_name = token + ".jpg", "t_" + token + ".jpg"
    _write(stored, payload)
    try:
        if thumb_name:
            _write(thumb_name, thumb)
        cur = db.execute(
            "INSERT INTO attachments (vehicle_id, repair_id, inspection_id, kind, stored_name, thumb_name, "
            "original_name, mime, size_bytes, sha256, uploaded_by) VALUES (?, NULL, ?, 'photo', ?, ?, ?, "
            "'image/jpeg', ?, ?, ?)",
            (row["vehicle_id"], iid, stored, thumb_name, _clean_name(f.filename), len(payload),
             hashlib.sha256(payload).hexdigest(), u["id"]))
        audit.log("attachment.upload", "pep_inspection", iid,
                  {"attachment_id": cur.lastrowid, "kind": "photo", "size": len(payload)})
    except Exception:
        for n in (stored, thumb_name):
            try:
                os.remove(_path(n))
            except OSError:
                pass
        raise
    return {"id": cur.lastrowid, "kind": "photo"}, 201
