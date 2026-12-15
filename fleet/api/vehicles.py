"""Véhicules : liste paginée, fiche, création, modification, positions pour la carte."""
import hashlib
import os
import secrets
import sqlite3

from flask import g, request, send_file

from . import bp
from .attachments import _clean_name, _path, _process_image, _write, delete_files
from .. import audit
from .. import permissions as perm
from .. import security as sec
from ..db import get_db
from ..http import ApiError, body, choice, like, num, page_args, page_out, s

VEHICLE_KINDS = ("truck", "trailer", "heavy_equipment", "car", "other")
VEHICLE_STATUS = ("active", "in_repair", "retired")
FIELDS = ("unit", "kind", "make", "model", "year", "plate", "vin", "depot_id", "status",
          "odometer_km", "geotab_device_id", "notes")
SORTS = {"unit": "v.unit", "odometer": "v.odometer_km", "last_seen": "v.last_seen", "status": "v.status",
         "kind": "v.kind"}


def valid_depot(depot_id):
    if depot_id is None:
        return None
    if not get_db().execute("SELECT 1 FROM depots WHERE id = ? AND active = 1", (depot_id,)).fetchone():
        raise ApiError("Dépôt invalide")
    return depot_id


def _values(d, cur=None):
    v = {k: (cur[k] if cur else None) for k in FIELDS}
    if not cur:
        v.update(kind="truck", status="active", odometer_km=0)
        if "unit" not in d:
            raise ApiError("Champ requis : unit")
    if "unit" in d:
        v["unit"] = s(d, "unit", 40, True)
    if "kind" in d:
        v["kind"] = choice(d, "kind", VEHICLE_KINDS, "truck")
    if "make" in d:
        v["make"] = s(d, "make", 60)
    if "model" in d:
        v["model"] = s(d, "model", 60)
    if "year" in d:
        v["year"] = num(d, "year", integer=True, minimum=1900, maximum=2100)
    if "plate" in d:
        v["plate"] = s(d, "plate", 20)
    if "vin" in d:
        vin = s(d, "vin", 30)
        v["vin"] = vin.upper() if vin else None
    if "depot_id" in d:
        v["depot_id"] = valid_depot(num(d, "depot_id", integer=True))
    if "status" in d:
        v["status"] = choice(d, "status", VEHICLE_STATUS, "active")
    if "odometer_km" in d:
        v["odometer_km"] = num(d, "odometer_km", default=0)
    if "geotab_device_id" in d:
        v["geotab_device_id"] = s(d, "geotab_device_id", 60)
    if "notes" in d:
        v["notes"] = s(d, "notes", 1000)
    return v


def _present(row, perms):
    d = dict(row)
    if "cost_cents" in d:
        d["total_cost"] = round((d.pop("cost_cents") or 0) / 100.0, 2)
    if d.get("photo_name"):
        d["photo_url"] = f"/api/v1/vehicles/{d['id']}/photo"
        d["photo_thumb_url"] = f"/api/v1/vehicles/{d['id']}/photo/thumb"
    return d


@bp.get("/vehicles")
@sec.require("vehicle.view", "vehicle.view_assigned", any_of=True)
def vehicles_list():
    u, perms, db, a = g.user, g.perms, get_db(), request.args
    scope, params = perm.vehicle_scope(u, perms)
    where = [scope]
    if a.get("q", "").strip():
        p = like(a["q"].strip())
        where.append("(v.unit LIKE ? ESCAPE '\\' OR v.plate LIKE ? ESCAPE '\\' OR v.vin LIKE ? ESCAPE '\\' "
                     "OR v.make LIKE ? ESCAPE '\\' OR v.model LIKE ? ESCAPE '\\')")
        params += [p] * 5
    for key, options in (("status", VEHICLE_STATUS), ("kind", VEHICLE_KINDS)):
        if a.get(key):
            if a[key] not in options:
                raise ApiError(f"Valeur invalide : {key}")
            where.append(f"v.{key} = ?")
            params.append(a[key])
    if a.get("depot_id"):
        where.append("v.depot_id = ?")
        params.append(num(a, "depot_id", integer=True))
    w = " AND ".join(where)
    page, per, offset = page_args()
    order = SORTS.get(a.get("sort"), "v.unit") + (" DESC" if a.get("dir") == "desc" else " ASC")
    extra = ""
    if "cost.view_all" in perms:
        extra = (", (SELECT COALESCE(SUM(r.labor_cents + r.parts_cents), 0) FROM repairs r "
                 "WHERE r.vehicle_id = v.id) AS cost_cents")
    total = db.execute(f"SELECT COUNT(*) FROM vehicles v WHERE {w}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT v.*, d.name AS depot_name{extra} FROM vehicles v LEFT JOIN depots d ON d.id = v.depot_id "
        f"WHERE {w} ORDER BY {order}, v.id LIMIT ? OFFSET ?", params + [per, offset]).fetchall()
    return page_out([_present(r, perms) for r in rows], total, page, per)


@bp.get("/vehicles/map")
@sec.require("map.view")
def vehicles_map():
    scope, params = perm.vehicle_scope(g.user, g.perms)
    rows = get_db().execute(
        f"SELECT v.id, v.unit, v.kind, v.make, v.model, v.status, v.odometer_km, v.last_lat, v.last_lon, "
        f"v.last_speed, v.last_seen FROM vehicles v WHERE {scope} AND v.last_lat IS NOT NULL "
        f"AND v.status != 'retired' ORDER BY v.unit", params).fetchall()
    return {"items": [dict(r) for r in rows]}


@bp.get("/vehicles/<int:vid>")
@sec.require("vehicle.view", "vehicle.view_assigned", any_of=True)
def vehicle_detail(vid):
    db, perms = get_db(), g.perms
    scope, params = perm.vehicle_scope(g.user, perms)
    extra = ""
    if "cost.view_all" in perms:
        extra = (", (SELECT COALESCE(SUM(r.labor_cents + r.parts_cents), 0) FROM repairs r "
                 "WHERE r.vehicle_id = v.id) AS cost_cents")
    row = db.execute(
        f"SELECT v.*, d.name AS depot_name{extra} FROM vehicles v LEFT JOIN depots d ON d.id = v.depot_id "
        f"WHERE v.id = ? AND {scope}", [vid] + params).fetchone()
    if not row:
        raise ApiError("Véhicule introuvable", 404)
    return _present(row, perms)


@bp.post("/vehicles")
@sec.require("vehicle.create")
def vehicle_create():
    v = _values(body())
    db = get_db()
    try:
        cur = db.execute(
            f"INSERT INTO vehicles ({','.join(FIELDS)}) VALUES ({','.join('?' * len(FIELDS))})",
            [v[k] for k in FIELDS])
    except sqlite3.IntegrityError:
        raise ApiError("Numéro d'unité ou identifiant Geotab déjà utilisé.", 409)
    audit.log("vehicle.create", "vehicle", cur.lastrowid, {k: v[k] for k in FIELDS if v[k] is not None})
    return {"id": cur.lastrowid}, 201


@bp.put("/vehicles/<int:vid>")
@sec.require("vehicle.edit")
def vehicle_update(vid):
    db, perms = get_db(), g.perms
    cur = perm.scoped_vehicle(db, g.user, perms, vid)
    if not cur:
        raise ApiError("Véhicule introuvable", 404)
    d = body()
    new = _values(d, dict(cur))
    if new["odometer_km"] != cur["odometer_km"] and "vehicle.odometer" not in perms:
        raise ApiError("Vous n'avez pas le droit de corriger le kilométrage.", 403, "forbidden")
    changes = audit.diff(dict(cur), new, FIELDS)
    if not changes:
        return {"ok": True}
    try:
        db.execute(
            f"UPDATE vehicles SET {', '.join(k + ' = ?' for k in FIELDS)}, "
            f"updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?",
            [new[k] for k in FIELDS] + [vid])
    except sqlite3.IntegrityError:
        raise ApiError("Numéro d'unité ou identifiant Geotab déjà utilisé.", 409)
    audit.log("vehicle.update", "vehicle", vid, changes)
    return {"ok": True}


# ------------------------------------------------------- photo de profil du véhicule
def _photo_row(vid):
    db, perms = get_db(), g.perms
    cur = perm.scoped_vehicle(db, g.user, perms, vid)
    if not cur:
        raise ApiError("Véhicule introuvable", 404)
    return dict(cur)


@bp.get("/vehicles/<int:vid>/photo")
@sec.require("vehicle.view", "vehicle.view_assigned", any_of=True)
def vehicle_photo(vid):
    return _send_photo(_photo_row(vid), thumb=False)


@bp.get("/vehicles/<int:vid>/photo/thumb")
@sec.require("vehicle.view", "vehicle.view_assigned", any_of=True)
def vehicle_photo_thumb(vid):
    return _send_photo(_photo_row(vid), thumb=True)


def _send_photo(v, thumb):
    name = v["photo_thumb_name"] if thumb else v["photo_name"]
    if not name:
        raise ApiError("Aucune photo pour ce véhicule", 404)
    path = _path(name)
    if not os.path.isfile(path):
        raise ApiError("Fichier introuvable", 404)
    resp = send_file(path, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


@bp.post("/vehicles/<int:vid>/photo")
@sec.require("vehicle.edit")
def vehicle_photo_upload(vid):
    from flask import current_app
    u, db = g.user, get_db()
    cur = _photo_row(vid)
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
    payload, thumb = _process_image(data)  # JPEG reencode, miniature, EXIF retire
    token = secrets.token_hex(16)
    stored, thumb_name = token + ".jpg", "t_" + token + ".jpg"
    _write(stored, payload)
    try:
        _write(thumb_name, thumb)
        db.execute("UPDATE vehicles SET photo_name = ?, photo_thumb_name = ?, "
                   "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?",
                   (stored, thumb_name, vid))
    except Exception:
        for n in (stored, thumb_name):
            try:
                os.remove(_path(n))
            except OSError:
                pass
        raise
    old = [{"stored_name": cur["photo_name"], "thumb_name": cur["photo_thumb_name"]}]
    delete_files(old)
    audit.log("vehicle.photo_update", "vehicle", vid,
              {"name": _clean_name(f.filename), "size": len(payload),
               "sha256": hashlib.sha256(payload).hexdigest()})
    return {"ok": True, "photo_url": f"/api/v1/vehicles/{vid}/photo",
            "photo_thumb_url": f"/api/v1/vehicles/{vid}/photo/thumb"}


@bp.delete("/vehicles/<int:vid>/photo")
@sec.require("vehicle.edit")
def vehicle_photo_delete(vid):
    db = get_db()
    cur = _photo_row(vid)
    if not cur["photo_name"]:
        raise ApiError("Aucune photo pour ce véhicule", 404)
    db.execute("UPDATE vehicles SET photo_name = NULL, photo_thumb_name = NULL, "
               "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?", (vid,))
    delete_files([{"stored_name": cur["photo_name"], "thumb_name": cur["photo_thumb_name"]}])
    audit.log("vehicle.photo_delete", "vehicle", vid)
    return {"ok": True}
