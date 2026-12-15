"""Reglages administres en base (table settings).

La 2FA n'est jamais obligatoire par defaut : l'administrateur choisit, dans
Parametres -> Securite, quels roles doivent s'inscrire a la 2FA. La variable
d'environnement REQUIRE_2FA_ROLES, si elle est definie (non vide), garde le
dessus : elle sert de valeur initiale / de contournement pour les deploiements
qui veulent forcer la 2FA sans passer par l'interface.
"""
import json

from flask import current_app

from .db import get_db

REQUIRE_2FA_KEY = "require_2fa_roles"


def get_setting(db, key, default=None):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except ValueError:
        return default


def set_setting(db, key, value):
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
               "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, json.dumps(value)))


def env_2fa_roles():
    return {r for r in (current_app.config.get("REQUIRE_2FA_ROLES") or set()) if r}


def effective_2fa_roles():
    """Roles pour lesquels la 2FA est obligatoire : la variable d'environnement
    l'emporte si elle est definie, sinon le reglage enregistre en base."""
    env = env_2fa_roles()
    if env:
        return env
    try:
        db = get_db()
        roles = get_setting(db, REQUIRE_2FA_KEY, [])
        return {r for r in (roles or []) if isinstance(r, str)}
    except Exception:
        return set()
