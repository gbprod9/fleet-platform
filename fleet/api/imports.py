"""Importation en lot (CSV) des véhicules et des utilisateurs.

Tout ou rien : si une seule ligne est invalide, rien n'est enregistré et toutes les erreurs sont renvoyées.
Le champ `dry_run=1` valide sans rien enregistrer (aperçu avant importation).
"""
import csv
import io
import re
import sqlite3
import unicodedata

from flask import g, request
from werkzeug.security import generate_password_hash

from . import bp
from .. import audit
from .. import security as sec
from ..db import get_db
from ..http import ApiError, s
from . import admin as adm
from . import vehicles as veh

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_ERRORS = 60


def _norm(x):
    x = unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", x).strip()


HEAD_VEHICLE = {
    "unit": "unit", "unite": "unit", "no unite": "unit", "numero d unite": "unit", "numero unite": "unit", "no": "unit",
    "kind": "kind", "type": "kind", "make": "make", "marque": "make", "model": "model", "modele": "model",
    "year": "year", "annee": "year", "plate": "plate", "plaque": "plate", "immatriculation": "plate",
    "vin": "vin", "niv": "vin", "depot": "depot", "site": "depot", "status": "status", "statut": "status",
    "odometer km": "odometer_km", "odometre": "odometer_km", "kilometrage": "odometer_km", "km": "odometer_km",
    "geotab": "geotab_device_id", "geotab device id": "geotab_device_id", "geotab device": "geotab_device_id",
    "id geotab": "geotab_device_id", "identifiant geotab": "geotab_device_id", "notes": "notes", "note": "notes",
}
HEAD_USER = {
    "full name": "full_name", "nom complet": "full_name", "nom": "full_name", "employe": "full_name",
    "username": "username", "identifiant": "username", "utilisateur": "username",
    "email": "email", "courriel": "email", "e mail": "email", "role": "role", "depot": "depot", "site": "depot",
    "vehicle": "vehicle", "vehicule": "vehicle", "unite": "vehicle", "unit": "vehicle", "vehicule assigne": "vehicle",
}
KIND_ALIASES = {
    "truck": "truck", "camion": "truck", "tracteur": "truck", "trailer": "trailer", "remorque": "trailer",
    "heavy equipment": "heavy_equipment", "equipement lourd": "heavy_equipment", "machinerie": "heavy_equipment",
    "machine": "heavy_equipment", "car": "car", "voiture": "car", "vehicule leger": "car", "auto": "car",
    "camionnette": "car", "other": "other", "autre": "other",
}
STATUS_ALIASES = {
    "active": "active", "actif": "active", "en service": "active", "in repair": "in_repair", "en reparation": "in_repair",
    "reparation": "in_repair", "retired": "retired", "retire": "retired", "hors service": "retired", "vendu": "retired",
}
ROLE_ALIASES = {"mecanicien": "mechanic", "mecano": "mechanic", "gerant": "manager", "gestionnaire": "manager",
                "chauffeur": "driver", "conducteur": "driver", "administrateur": "admin"}

TEMPLATE_VEHICLES = ("unit;kind;make;model;year;plate;vin;depot;status;odometer_km;geotab_device_id;notes\r\n"
                     "C-0001;camion;Freightliner;M2 106;2019;A12 345;1FUJGLDR5KLXXXXXX;Montréal;actif;245000;;\r\n"
                     "R-0001;remorque;Manac;Fourgon 53;2018;;;Montréal;actif;0;;\r\n"
                     "E-0001;équipement lourd;Caterpillar;320 GC;2020;;;Québec;actif;4120;;\r\n")
TEMPLATE_USERS = ("full_name;username;email;role;depot;vehicle\r\n"
                  "Marc Tremblay;;marc@exemple.com;mécanicien;Montréal;\r\n"
                  "Julie Gagnon;jgagnon;julie@exemple.com;gérant;Montréal;\r\n"
                  "Paul Roy;;;chauffeur;Québec;C-0001\r\n")


def _read_csv(headmap):
    f = request.files.get("file")
    if not f:
        raise ApiError("Aucun fichier reçu.")
    raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ApiError("Fichier trop volumineux (2 Mo maximum).", 413)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")  # export Excel français
    if not text.strip():
        raise ApiError("Le fichier est vide.")
    first = text.splitlines()[0]
    delim = max(";,\t", key=first.count)
    rd = csv.reader(io.StringIO(text), delimiter=delim)
    try:
        head = next(rd)
    except StopIteration:
        raise ApiError("Le fichier est vide.")
    cols = []
    for h in head:
        cols.append(headmap.get(_norm(h)))
    if not any(cols):
        raise ApiError("Aucune colonne reconnue. Téléchargez le modèle CSV et reprenez ses titres de colonnes.")
    rows = []
    for i, r in enumerate(rd, start=2):
        if not any(c.strip() for c in r):
            continue
        rows.append((i, {cols[j]: c.strip() for j, c in enumerate(r) if j < len(cols) and cols[j]}))
        if len(rows) > MAX_ROWS:
            raise ApiError(f"Trop de lignes (maximum {MAX_ROWS} par importation).", 413)
    if not rows:
        raise ApiError("Aucune ligne de données.")
    return rows, [c for c in cols if c]


def _dry():
    return request.form.get("dry_run") in ("1", "true")


def _raise_errors(errors):
    raise ApiError(f"{len(errors)} ligne(s) invalide(s) : rien n'a été importé. Corrigez le fichier et recommencez.",
                   422, "import_failed", {"errors": errors[:MAX_ERRORS], "error_count": len(errors)})


def _depot_resolver(create_ok, forced):
    """Retourne une fonction nom de dépôt -> id. Crée le dépôt s'il est permis et absent."""
    db = get_db()
    cache = {n.lower(): i for i, n in db.execute("SELECT id, name FROM depots WHERE active = 1")}
    created = []

    def resolve(name):
        if forced is not None:
            if name and name.lower() not in {k for k, v in cache.items() if v == forced}:
                raise ApiError("Vous ne pouvez importer que pour votre propre dépôt.")
            return forced
        if not name:
            return None
        k = name.lower()
        if k not in cache:
            if not create_ok:
                raise ApiError(f"Dépôt inconnu : {name}")
            if len(name) > 100:
                raise ApiError("Nom de dépôt trop long.")
            cur = db.execute("INSERT INTO depots (name) VALUES (?)", (name,))
            cache[k] = cur.lastrowid
            created.append(name)
        return cache[k]
    resolve.created = created
    return resolve


def _enum(val, aliases, label):
    if not val:
        return None
    k = _norm(val)
    if k in aliases:
        return aliases[k]
    raise ApiError(f"{label} inconnu : {val}")


def _clean_num(v):
    return re.sub(r"[\s  ]", "", v or "").replace(",", ".")


@bp.get("/import/template/<kind>")
@sec.require("vehicle.create", "user.manage", any_of=True)
def import_template(kind):
    if kind not in ("vehicles", "users"):
        raise ApiError("Modèle introuvable", 404)
    from flask import Response
    data = TEMPLATE_VEHICLES if kind == "vehicles" else TEMPLATE_USERS
    return Response("﻿" + data, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=modele-{kind}.csv"})


@bp.post("/vehicles/import")
@sec.require("vehicle.create")
def vehicles_import():
    rows, _ = _read_csv(HEAD_VEHICLE)
    db, u = get_db(), g.user
    forced = u["depot_id"] if (u["role"] != "admin" and u["depot_id"]) else None
    resolve = _depot_resolver("depot.manage" in g.perms, forced)
    seen_units, seen_geo, errors, made = set(), set(), [], 0
    for line, r in rows:
        try:
            d = {k: v for k, v in r.items() if v != ""}
            d["kind"] = _enum(d.get("kind"), KIND_ALIASES, "Type") or "truck"
            d["status"] = _enum(d.get("status"), STATUS_ALIASES, "Statut") or "active"
            for k in ("odometer_km", "year"):
                if k in d:
                    d[k] = _clean_num(d[k])
            d["depot_id"] = resolve(d.pop("depot", None))
            v = veh._values(d)
            ku = v["unit"].lower()
            if ku in seen_units:
                raise ApiError(f"Numéro d'unité en double dans le fichier : {v['unit']}")
            seen_units.add(ku)
            if v["geotab_device_id"]:
                if v["geotab_device_id"] in seen_geo:
                    raise ApiError("Identifiant Geotab en double dans le fichier.")
                seen_geo.add(v["geotab_device_id"])
            try:
                db.execute(f"INSERT INTO vehicles ({','.join(veh.FIELDS)}) VALUES ({','.join('?' * len(veh.FIELDS))})",
                           [v[k] for k in veh.FIELDS])
            except sqlite3.IntegrityError:
                raise ApiError(f"Déjà existant (numéro d'unité ou Geotab) : {v['unit']}")
            made += 1
        except ApiError as e:
            errors.append({"line": line, "message": e.msg})
    if errors:
        _raise_errors(errors)
    out = {"vehicles": made, "depots_created": resolve.created, "dry_run": _dry()}
    if _dry():
        db.rollback()
    else:
        audit.log("vehicle.import", "vehicle", None, {"count": made, "depots_created": resolve.created})
    return out


@bp.post("/users/import")
@sec.require("user.manage")
def users_import():
    rows, _ = _read_csv(HEAD_USER)
    db = get_db()
    roles = {r["code"]: r["code"] for r in db.execute("SELECT code FROM roles")}
    for r in db.execute("SELECT code, label FROM roles"):
        roles[_norm(r["label"])] = r["code"]
    roles.update({k: v for k, v in ROLE_ALIASES.items() if v in roles.values()})
    resolve = _depot_resolver("depot.manage" in g.perms, None)
    units = {r["unit"].lower(): r["id"] for r in db.execute("SELECT id, unit FROM vehicles")}
    taken = {r[0].lower() for r in db.execute("SELECT username FROM users")}
    errors, made, dry = [], [], _dry()
    for line, r in rows:
        try:
            name = s(r, "full_name", 100, True)
            role = roles.get(_norm(r.get("role")))
            if not role:
                raise ApiError(f"Rôle inconnu ou manquant : {r.get('role') or '(vide)'}")
            if role == "admin" and not adm._is_admin():
                raise ApiError("Seul un administrateur peut créer un administrateur.")
            uname = r.get("username") or ""
            if not uname:
                base = _norm(name).replace(" ", ".")[:50] or "utilisateur"
                uname, n = base, 2
                while uname.lower() in taken:
                    uname, n = f"{base}{n}", n + 1
            if not adm.USERNAME_RE.fullmatch(uname):
                raise ApiError("Identifiant : 3 à 60 caractères (lettres, chiffres, . _ - @).")
            if uname.lower() in taken:
                raise ApiError(f"Identifiant déjà utilisé : {uname}")
            vid = None
            if r.get("vehicle"):
                vid = units.get(r["vehicle"].lower())
                if not vid:
                    raise ApiError(f"Véhicule inconnu : {r['vehicle']}")
            email = s(r, "email", 150)
            if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ApiError(f"Courriel invalide : {email}")
            depot = resolve(r.get("depot"))
            taken.add(uname.lower())
            pw = None
            if not dry:
                pw = sec.generate_temp_password()
                db.execute(
                    "INSERT INTO users (username, full_name, email, role, password_hash, depot_id, vehicle_id, "
                    "must_change_password, password_changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
                    (uname, name, email, role, generate_password_hash(pw), depot, vid, sec.now_iso()))
            made.append({"username": uname, "full_name": name, "role": role, "temporary_password": pw})
        except ApiError as e:
            errors.append({"line": line, "message": e.msg})
    if errors:
        _raise_errors(errors)
    if dry:
        db.rollback()
    else:
        audit.log("user.import", "user", None, {"count": len(made), "usernames": [m["username"] for m in made][:200]})
    return {"users": len(made), "depots_created": resolve.created, "dry_run": dry,
            "accounts": [] if dry else made}
