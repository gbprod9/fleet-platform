"""Connecteur Geotab (API MyGeotab, JSON-RPC).

Modes (variable GEOTAB_MODE / identifiants) :
  - "disabled"   : aucun identifiant configuré -> la synchronisation est refusée.
  - "simulation" : GEOTAB_MODE=simulation -> positions et kilométrage fictifs.
  - "live"       : GEOTAB_DATABASE, GEOTAB_USER et GEOTAB_PASSWORD définis.

Variables optionnelles : GEOTAB_SERVER (défaut my.geotab.com).

ATTENTION : le mode "live" n'a pas pu être testé contre un vrai compte Geotab
(aucun compte disponible lors de la création). Il est donc expérimental : la
synchronisation réelle exige une confirmation explicite, soit la variable
GEOTAB_LIVE_CONFIRMED=1, soit une case à cocher dans l'interface à chaque
synchronisation. À valider sur un petit groupe de véhicules dès que le
compte existe.
"""
import json
import os
import random
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone


class GeotabError(Exception):
    pass


def mode():
    if os.environ.get("GEOTAB_MODE", "").strip().lower() == "simulation":
        return "simulation"
    if all(os.environ.get(k) for k in ("GEOTAB_DATABASE", "GEOTAB_USER", "GEOTAB_PASSWORD")):
        return "live"
    return "disabled"


def live_confirmed():
    """Le mode réel est expérimental (jamais testé contre un vrai compte) : il
    faut confirmer explicitement avec GEOTAB_LIVE_CONFIRMED=1."""
    return os.environ.get("GEOTAB_LIVE_CONFIRMED", "").strip() == "1"


def fetch_snapshots(vehicles):
    """vehicles : liste de dicts (id, geotab_device_id, odometer_km, last_lat, last_lon).

    Retourne {vehicle_id: {lat, lon, speed, odometer_km, time}}.
    """
    m = mode()
    if m == "simulation":
        return _simulate(vehicles)
    if m == "live":
        return _Live().snapshots(vehicles)
    raise GeotabError("Geotab n'est pas configuré.")


# --------------------------------------------------------------------------
# Simulation
# --------------------------------------------------------------------------
def _simulate(vehicles):
    rnd = random.Random()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = {}
    for v in vehicles:
        lat = v["last_lat"] if v.get("last_lat") is not None else 45.50 + rnd.uniform(-0.2, 0.2)
        lon = v["last_lon"] if v.get("last_lon") is not None else -73.57 + rnd.uniform(-0.25, 0.25)
        moving = rnd.random() < 0.6
        add_km = 0.0
        speed = 0.0
        if moving:
            lat += rnd.uniform(-0.01, 0.01)
            lon += rnd.uniform(-0.012, 0.012)
            speed = rnd.uniform(20, 90)
            add_km = rnd.uniform(3, 40)
        out[v["id"]] = {
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "speed": round(speed, 1),
            "odometer_km": round((v.get("odometer_km") or 0) + add_km, 1),
            "time": now,
        }
    return out


# --------------------------------------------------------------------------
# API MyGeotab
# --------------------------------------------------------------------------
ODOMETER_DIAGNOSTICS = ("DiagnosticOdometerAdjustmentId", "DiagnosticOdometerId")


def _chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


class _Live:
    def __init__(self):
        self.server = os.environ.get("GEOTAB_SERVER", "my.geotab.com")
        self.creds = None

    def _post(self, method, params):
        url = f"https://{self.server}/apiv1"
        body = json.dumps({"method": method, "params": params}).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json; charset=utf-8"}
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                res = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise GeotabError(f"Connexion à Geotab impossible : {e}")
        if isinstance(res, dict) and "error" in res:
            err = res["error"] or {}
            msg = ((err.get("errors") or [{}])[0].get("message")) or err.get("message") or "erreur inconnue"
            raise GeotabError(f"Geotab : {msg}")
        return res.get("result")

    def login(self):
        r = self._post("Authenticate", {
            "database": os.environ["GEOTAB_DATABASE"],
            "userName": os.environ["GEOTAB_USER"],
            "password": os.environ["GEOTAB_PASSWORD"],
        })
        path = r.get("path")
        if path and path != "ThisServer":
            self.server = path
        self.creds = r["credentials"]

    def call(self, method, params):
        return self._post(method, {**params, "credentials": self.creds})

    def snapshots(self, vehicles):
        wanted = {v["geotab_device_id"]: v for v in vehicles if v.get("geotab_device_id")}
        if not wanted:
            return {}
        self.login()

        out = {}
        infos = self.call("Get", {"typeName": "DeviceStatusInfo"}) or []
        for i in infos:
            did = (i.get("device") or {}).get("id")
            v = wanted.get(did)
            lat, lon = i.get("latitude"), i.get("longitude")
            if not v or lat in (None, 0) or lon in (None, 0):
                continue
            out[v["id"]] = {
                "lat": lat, "lon": lon,
                "speed": i.get("speed"),
                "odometer_km": None,
                "time": i.get("dateTime"),
            }

        # Odomètre (en mètres dans Geotab) : dernière valeur des 3 derniers jours.
        now = datetime.now(timezone.utc)
        since = (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        until = now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        for diag in ODOMETER_DIAGNOSTICS:
            todo = [d for d, v in wanted.items()
                    if v["id"] in out and out[v["id"]]["odometer_km"] is None]
            if not todo:
                break
            for chunk in _chunks(todo, 40):
                calls = [{"method": "Get", "params": {
                    "typeName": "StatusData",
                    "search": {
                        "deviceSearch": {"id": did},
                        "diagnosticSearch": {"id": diag},
                        "fromDate": since, "toDate": until,
                    }}} for did in chunk]
                results = self.call("ExecuteMultiCall", {"calls": calls}) or []
                for did, rows in zip(chunk, results):
                    if not rows:
                        continue
                    last = max(rows, key=lambda r: r.get("dateTime", ""))
                    out[wanted[did]["id"]]["odometer_km"] = round(last["data"] / 1000.0, 1)
        return out
