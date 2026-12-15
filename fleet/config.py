"""Configuration centralisée, lue depuis les variables d'environnement."""
import os
import secrets
from pathlib import Path

BASE = str(Path(__file__).resolve().parent.parent)


def _int(env, key, default):
    try:
        return int(env.get(key, default))
    except ValueError:
        raise SystemExit(f"Variable {key} invalide : un entier est attendu.")


def load(env=None):
    env = os.environ if env is None else env
    mode = env.get("FLEET_ENV", "production").lower()
    data_dir = env.get("FLEET_DATA_DIR", os.path.join(BASE, "data"))
    os.makedirs(data_dir, mode=0o700, exist_ok=True)

    secret = env.get("SECRET_KEY")
    if not secret:
        path = os.path.join(data_dir, ".secret_key")
        if os.path.exists(path):
            secret = Path(path).read_text().strip()
        else:
            secret = secrets.token_hex(32)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secret)

    return {
        "BASE": BASE,
        "ENV": mode,
        "SECRET_KEY": secret,
        "DATA_DIR": data_dir,
        "DB_PATH": env.get("FLEET_DB", os.path.join(data_dir, "fleet.db")),
        "UPLOAD_DIR": env.get("FLEET_UPLOAD_DIR", os.path.join(data_dir, "uploads")),
        "APP_NAME": env.get("APP_NAME", "Gestion de flotte"),
        "CURRENCY": env.get("CURRENCY", "CAD"),
        # Sécurisé par défaut : le cookie de session n'est envoyé qu'en HTTPS en production.
        "COOKIE_SECURE": env.get("COOKIE_SECURE", "1" if mode == "production" else "0") == "1",
        "SESSION_IDLE_MINUTES": _int(env, "SESSION_IDLE_MINUTES", 30),
        "SESSION_MAX_HOURS": _int(env, "SESSION_MAX_HOURS", 12),
        "MAX_UPLOAD_MB": _int(env, "MAX_UPLOAD_MB", 12),
        "REQUIRE_2FA_ROLES": {r.strip() for r in env.get("REQUIRE_2FA_ROLES", "").split(",") if r.strip()},
        "PASSWORD_MIN_LENGTH": _int(env, "PASSWORD_MIN_LENGTH", 12),
        "LOCKOUT_THRESHOLD": _int(env, "LOCKOUT_THRESHOLD", 5),
        "LOCKOUT_MINUTES": _int(env, "LOCKOUT_MINUTES", 15),
        "MAINT_SOON_KM": _int(env, "MAINT_SOON_KM", 1500),
        "MAINT_SOON_DAYS": _int(env, "MAINT_SOON_DAYS", 14),
        "PAGE_SIZE": 50,
        "PAGE_SIZE_MAX": 200,
        "PROXY_HOPS": _int(env, "FLEET_PROXY_HOPS", 0),
    }
