"""Journal d'audit : qui a fait quoi, quand, depuis quelle adresse (en ajout seulement)."""
import json

from flask import g, has_request_context, request

from .db import get_db


def write(conn, action, entity=None, entity_id=None, detail=None, user_id=None, username=None, ip=None):
    conn.execute(
        "INSERT INTO audit_log (user_id, username, action, entity, entity_id, detail, ip) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, username, action, entity, None if entity_id is None else str(entity_id),
         None if detail is None else json.dumps(detail, ensure_ascii=False, default=str), ip),
    )


def log(action, entity=None, entity_id=None, detail=None, actor=None):
    """Enregistre dans la transaction de la requête en cours."""
    u = actor or (g.get("user") if has_request_context() else None) or {}
    write(get_db(), action, entity, entity_id, detail, u.get("id"), u.get("username"), request.remote_addr)


def diff(old, new, fields):
    return {f: [old.get(f), new.get(f)] for f in fields if old.get(f) != new.get(f)}
