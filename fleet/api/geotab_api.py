"""Synchronisation Geotab : position, vitesse et kilométrage des véhicules."""
from flask import g, request

from . import bp
from .. import audit
from .. import geotab
from .. import permissions as perm
from .. import security as sec
from ..db import get_db
from ..http import ApiError


@bp.get("/geotab/status")
@sec.require("map.view")
def geotab_status():
    m = geotab.mode()
    return {"mode": m, "live_experimental": m == "live", "live_confirmed": geotab.live_confirmed()}


@bp.post("/geotab/sync")
@sec.require("geotab.sync")
def geotab_sync():
    m = geotab.mode()
    if m == "disabled":
        raise ApiError("Geotab n'est pas encore configuré (variables GEOTAB_*, voir la documentation).", 409,
                       "geotab_disabled")
    confirmed = geotab.live_confirmed()
    if m == "live" and not confirmed:
        # Confirmation explicite pour le mode réel, jamais testé contre un vrai
        # compte : case à cocher dans l'interface, ou GEOTAB_LIVE_CONFIRMED=1.
        d = request.get_json(silent=True) or {}
        if d.get("confirm_live") is not True:
            raise ApiError(
                "Le mode réel Geotab est expérimental : il n'a jamais été testé contre un vrai compte. "
                "Cochez la confirmation dans l'interface, ou définissez GEOTAB_LIVE_CONFIRMED=1, puis "
                "validez sur un petit groupe de véhicules avant le déploiement général.", 409,
                "geotab_live_unconfirmed")
        confirmed = True
    sec.ip_limit(f"geotab:{g.user['id']}", 10, 300)
    db = get_db()
    scope, params = perm.vehicle_scope(g.user, g.perms)
    vehicles = [dict(r) for r in db.execute(
        f"SELECT v.id, v.geotab_device_id, v.odometer_km, v.last_lat, v.last_lon FROM vehicles v "
        f"WHERE {scope} AND v.status != 'retired'", params)]
    try:
        snapshots = geotab.fetch_snapshots(vehicles)
    except geotab.GeotabError as e:
        raise ApiError(str(e), 502, "geotab_error")
    db.executemany(
        "UPDATE vehicles SET last_lat = ?, last_lon = ?, last_speed = ?, last_seen = ?, "
        "odometer_km = MAX(odometer_km, COALESCE(?, odometer_km)) WHERE id = ?",
        [(x["lat"], x["lon"], x.get("speed"), x.get("time"), x.get("odometer_km"), vid)
         for vid, x in snapshots.items()])
    audit.log("geotab.sync", "geotab", None, {"mode": m, "updated": len(snapshots), "requested": len(vehicles),
                                              "live_confirmed": confirmed})
    return {"updated": len(snapshots), "requested": len(vehicles), "mode": m}
    db = get_db()
    scope, params = perm.vehicle_scope(g.user, g.perms)
    vehicles = [dict(r) for r in db.execute(
        f"SELECT v.id, v.geotab_device_id, v.odometer_km, v.last_lat, v.last_lon FROM vehicles v "
        f"WHERE {scope} AND v.status != 'retired'", params)]
    try:
        snapshots = geotab.fetch_snapshots(vehicles)
    except geotab.GeotabError as e:
        raise ApiError(str(e), 502, "geotab_error")
    db.executemany(
        "UPDATE vehicles SET last_lat = ?, last_lon = ?, last_speed = ?, last_seen = ?, "
        "odometer_km = MAX(odometer_km, COALESCE(?, odometer_km)) WHERE id = ?",
        [(x["lat"], x["lon"], x.get("speed"), x.get("time"), x.get("odometer_km"), vid)
         for vid, x in snapshots.items()])
    audit.log("geotab.sync", "geotab", None, {"mode": m, "updated": len(snapshots), "requested": len(vehicles)})
    return {"updated": len(snapshots), "requested": len(vehicles), "mode": m}
