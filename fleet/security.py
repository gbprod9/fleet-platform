"""Authentification, sessions, mots de passe, 2FA (TOTP), en-têtes de sécurité."""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import quote, urlparse

from flask import current_app, g, request, session

from . import db as dbm
from . import permissions as perm
from . import settings
from .http import ApiError


# ------------------------------------------------------------------- temps
def now_dt():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def now_iso():
    return iso(now_dt())


# ------------------------------------------------------------ mots de passe
_COMMON = {"password", "motdepasse", "123456789012", "azertyuiop12", "qwertyuiop12", "changeme1234"}
_ALPHA = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def validate_password(pw, username=""):
    n = current_app.config["PASSWORD_MIN_LENGTH"]
    if len(pw) < n:
        return f"Le mot de passe doit contenir au moins {n} caractères."
    if len(pw) > 128:
        return "Le mot de passe est trop long (128 caractères maximum)."
    kinds = sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if kinds < 3:
        return "Utilisez au moins trois types de caractères (minuscules, majuscules, chiffres, symboles)."
    if username and username.lower() in pw.lower():
        return "Le mot de passe ne doit pas contenir l'identifiant."
    if pw.lower() in _COMMON:
        return "Ce mot de passe est trop courant."
    return None


def generate_temp_password():
    chars = [secrets.choice("abcdefghijkmnpqrstuvwxyz"), secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ"),
             secrets.choice("23456789"), secrets.choice("!#$%*+-=?@")]
    chars += [secrets.choice(_ALPHA) for _ in range(12)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


# -------------------------------------------------------------- TOTP (2FA)
def _fernet():
    from cryptography.fernet import Fernet
    key = base64.urlsafe_b64encode(
        hashlib.sha256(b"fleet-totp|" + current_app.config["SECRET_KEY"].encode()).digest())
    return Fernet(key)


def encrypt_secret(value):
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value):
    return _fernet().decrypt(value.encode()).decode()


def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def _hotp(key, counter, digits=6):
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def totp_code(secret_b32, at=None):
    return _hotp(base64.b32decode(secret_b32, casefold=True), int((at or time.time()) // 30))


def verify_totp(secret_b32, code, last_step=None):
    """Retourne le pas de temps accepté, ou None. Un code déjà utilisé est refusé (anti-rejeu)."""
    code = (code or "").replace(" ", "")
    if not re.fullmatch(r"\d{6}", code):
        return None
    key = base64.b32decode(secret_b32, casefold=True)
    now_step = int(time.time() // 30)
    for offset in (0, -1, 1):
        step = now_step + offset
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_hotp(key, step), code):
            return step
    return None


def totp_uri(secret_b32, username):
    issuer = current_app.config["APP_NAME"]
    return (f"otpauth://totp/{quote(issuer)}:{quote(username)}"
            f"?secret={secret_b32}&issuer={quote(issuer)}")


def totp_qr_data_uri(secret_b32, username):
    """Code QR (SVG, data URI) de l'adresse otpauth, à scanner avec une application
    d'authentification. Généré localement, sans service externe."""
    import segno
    return segno.make(totp_uri(secret_b32, username)).svg_data_uri(scale=4)


def needs_2fa_enrollment(user):
    """Vrai si le role de l'utilisateur doit s'inscrire a la 2FA (reglage
    administrateur, ou variable d'environnement si elle est definie) et que
    la 2FA n'est pas deja activee. Par defaut, aucun role n'est force."""
    return user["role"] in settings.effective_2fa_roles() and not user["totp_enabled"]


# ----------------------------------------------------------------- sessions
def login_user(user):
    now = int(time.time())
    session.clear()
    session.update(uid=user["id"], sv=user["session_version"], iat=now, last=now)


def logout_user():
    session.clear()


def current_user():
    if "user" in g:
        return g.user
    g.user, g.perms = None, frozenset()
    uid = session.get("uid")
    if not uid:
        return None
    conf, now = current_app.config, time.time()
    last, iat = session.get("last", 0), session.get("iat", 0)
    if now - last > conf["SESSION_IDLE_MINUTES"] * 60 or now - iat > conf["SESSION_MAX_HOURS"] * 3600:
        session.clear()
        return None
    db = dbm.get_db()
    row = db.execute("SELECT * FROM users WHERE id = ? AND active = 1", (uid,)).fetchone()
    if not row or row["session_version"] != session.get("sv"):
        session.clear()
        return None
    g.user = dict(row)
    g.perms = perm.user_permissions(db, g.user)
    if now - last > 60:
        session["last"] = int(now)
    return g.user


def require(*perms, any_of=False, pending_ok=False):
    """Exige une session valide et les permissions indiquées (toutes, ou l'une d'elles si any_of)."""
    def deco(fn):
        @wraps(fn)
        def wrap(*a, **k):
            u = current_user()
            if not u:
                raise ApiError("Authentification requise", 401, "auth_required")
            if not pending_ok:
                if u["must_change_password"]:
                    raise ApiError("Changement de mot de passe requis", 403, "password_change_required")
                if needs_2fa_enrollment(u):
                    raise ApiError("Activation de l'authentification à deux facteurs requise", 403,
                                   "2fa_enrollment_required")
            if perms:
                have = [p in g.perms for p in perms]
                if not (any(have) if any_of else all(have)):
                    raise ApiError("Accès refusé", 403, "forbidden")
            return fn(*a, **k)
        return wrap
    return deco


# ---------------------------------------------------- limitation par adresse IP
# Compteur en base de données (table ip_rate_limits) : il fonctionne avec
# plusieurs processus gunicorn et survit aux redémarrages, contrairement à
# un compteur en mémoire. La connexion est dédiée et validée immédiatement :
# une tentative enregistrée n'est pas perdue si la requête échoue ensuite
# (la connexion de la requête, elle, est annulée en cas d'erreur).
def ip_limit(key, limit, window):
    now = time.time()
    conn = dbm.connect(current_app.config["DB_PATH"])
    try:
        conn.execute("DELETE FROM ip_rate_limits WHERE ts < ?", (now - max(window, 86400),))
        n = conn.execute(
            "SELECT COUNT(*) FROM ip_rate_limits WHERE key = ? AND ts >= ?",
            (key, now - window)).fetchone()[0]
        if n >= limit:
            conn.commit()
            raise ApiError("Trop de tentatives. Réessayez dans quelques minutes.", 429, "rate_limited")
        conn.execute("INSERT INTO ip_rate_limits (key, ts) VALUES (?, ?)", (key, now))
        conn.commit()
    finally:
        conn.close()


# ----------------------------------------------- CSRF et en-têtes de sécurité
def init_app(app):
    @app.before_request
    def _csrf_guard():
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("X-Requested-With") != "fleet":
                raise ApiError("Requête refusée", 403, "csrf")
            origin = request.headers.get("Origin")
            if origin and urlparse(origin).netloc != request.host:
                raise ApiError("Origine non autorisée", 403, "csrf")

    @app.after_request
    def _headers(resp):
        h = resp.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "same-origin"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Permissions-Policy"] = "geolocation=(), microphone=(), payment=()"
        h["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            "style-src 'self'; style-src-attr 'unsafe-inline'; "
            "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'; object-src 'none'"
        )
        if app.config["COOKIE_SECURE"]:
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.path.startswith("/api/") and "Cache-Control" not in h:
            h["Cache-Control"] = "no-store"
        return resp
