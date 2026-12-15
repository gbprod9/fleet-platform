"""Connexion, session, mot de passe, authentification à deux facteurs."""
from datetime import timedelta
from flask import current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import bp
from .. import audit
from .. import security as sec
from .. import settings
from ..db import get_db
from ..http import ApiError, body

_DUMMY = generate_password_hash("mot-de-passe-factice-temps-constant")


def me_payload(u, perms):
    conf = current_app.config
    role = get_db().execute("SELECT label FROM roles WHERE code = ?", (u["role"],)).fetchone()
    return {
        "id": u["id"], "username": u["username"], "full_name": u["full_name"], "email": u["email"],
        "role": u["role"], "role_label": role["label"] if role else u["role"],
        "depot_id": u["depot_id"], "vehicle_id": u["vehicle_id"],
        "permissions": sorted(perms),
        "must_change_password": bool(u["must_change_password"]),
        "must_enroll_2fa": sec.needs_2fa_enrollment(u),
        "totp_enabled": bool(u["totp_enabled"]),
        "app_name": conf["APP_NAME"], "currency": conf["CURRENCY"],
        "max_upload_mb": conf["MAX_UPLOAD_MB"],
    }


@bp.get("/meta")
def meta():
    return {"app_name": current_app.config["APP_NAME"]}


def _register_failure(db, user):
    conf = current_app.config
    n = user["failed_attempts"] + 1
    if n >= conf["LOCKOUT_THRESHOLD"]:
        until = sec.iso(sec.now_dt() + timedelta(minutes=conf["LOCKOUT_MINUTES"]))
        db.execute("UPDATE users SET failed_attempts = 0, locked_until = ? WHERE id = ?", (until, user["id"]))
        audit.log("auth.lockout", "user", user["id"], {"until": until}, actor=user)
    else:
        db.execute("UPDATE users SET failed_attempts = ? WHERE id = ?", (n, user["id"]))


@bp.post("/auth/login")
def login():
    d = body()
    username = str(d.get("username", "")).strip()[:80]
    password = str(d.get("password", ""))[:256]
    otp = str(d.get("otp", "") or "").strip()
    sec.ip_limit(f"login:{request.remote_addr}", 30, 300)

    db = get_db()
    row = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    u = dict(row) if row else None
    now = sec.now_iso()

    if u and u["locked_until"] and u["locked_until"] > now:
        audit.log("auth.login_blocked", "user", u["id"], actor=u)
        db.commit()
        raise ApiError("Compte temporairement verrouillé. Réessayez plus tard ou contactez un administrateur.",
                       423, "locked")

    ok = check_password_hash(u["password_hash"] if u else _DUMMY, password)
    if not (u and u["active"] and ok):
        if u and u["active"]:
            _register_failure(db, u)
        audit.log("auth.login_failed", "user", u["id"] if u else None, {"username": username},
                  actor=u or {"id": None, "username": username})
        db.commit()
        raise ApiError("Identifiant ou mot de passe invalide.", 401, "invalid_credentials")

    if u["totp_enabled"]:
        if not otp:
            raise ApiError("Code de vérification requis.", 401, "otp_required")
        step = sec.verify_totp(sec.decrypt_secret(u["totp_secret"]), otp, u["totp_last_step"])
        if step is None:
            _register_failure(db, u)
            audit.log("auth.otp_failed", "user", u["id"], actor=u)
            db.commit()
            raise ApiError("Code de vérification invalide.", 401, "invalid_otp")
        db.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, u["id"]))

    db.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL, last_login_at = ? WHERE id = ?",
               (now, u["id"]))
    sec.login_user(u)
    audit.log("auth.login", "user", u["id"], actor=u)
    user = sec.current_user()
    return me_payload(user, g.perms)


@bp.post("/auth/logout")
def logout():
    u = sec.current_user()
    if u:
        audit.log("auth.logout", "user", u["id"])
    sec.logout_user()
    return {"ok": True}


@bp.get("/auth/me")
@sec.require(pending_ok=True)
def me():
    return me_payload(g.user, g.perms)


@bp.post("/auth/change-password")
@sec.require(pending_ok=True)
def change_password():
    d, u, db = body(), g.user, get_db()
    current, new = str(d.get("current_password", "")), str(d.get("new_password", ""))
    if not check_password_hash(u["password_hash"], current):
        audit.log("auth.password_change_failed", "user", u["id"])
        db.commit()
        raise ApiError("Le mot de passe actuel est incorrect.", 400, "wrong_password")
    problem = sec.validate_password(new, u["username"])
    if problem:
        raise ApiError(problem)
    if check_password_hash(u["password_hash"], new):
        raise ApiError("Le nouveau mot de passe doit être différent de l'ancien.")
    db.execute(
        "UPDATE users SET password_hash = ?, must_change_password = 0, password_changed_at = ?, "
        "session_version = session_version + 1 WHERE id = ?",
        (generate_password_hash(new), sec.now_iso(), u["id"]))
    audit.log("auth.password_change", "user", u["id"])
    fresh = dict(db.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone())
    sec.login_user(fresh)  # les autres sessions de cet utilisateur sont invalidées
    return {"ok": True}


@bp.post("/auth/totp/setup")
@sec.require(pending_ok=True)
def totp_setup():
    u, db = g.user, get_db()
    if u["totp_enabled"]:
        raise ApiError("L'authentification à deux facteurs est déjà activée.", 409)
    secret = sec.new_totp_secret()
    db.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (sec.encrypt_secret(secret), u["id"]))
    return {"secret": secret, "uri": sec.totp_uri(secret, u["username"]),
            "qr": sec.totp_qr_data_uri(secret, u["username"])}


@bp.post("/auth/totp/enable")
@sec.require(pending_ok=True)
def totp_enable():
    d, u, db = body(), g.user, get_db()
    if u["totp_enabled"] or not u["totp_secret"]:
        raise ApiError("Aucune activation en cours.", 409)
    step = sec.verify_totp(sec.decrypt_secret(u["totp_secret"]), str(d.get("code", "")), u["totp_last_step"])
    if step is None:
        raise ApiError("Code invalide. Vérifiez l'heure de votre appareil et réessayez.")
    db.execute("UPDATE users SET totp_enabled = 1, totp_last_step = ? WHERE id = ?", (step, u["id"]))
    audit.log("auth.2fa_enabled", "user", u["id"])
    return {"ok": True}


@bp.post("/auth/totp/disable")
@sec.require(pending_ok=True)
def totp_disable():
    d, u, db = body(), g.user, get_db()
    if u["role"] in settings.effective_2fa_roles():
        raise ApiError("L'authentification à deux facteurs est obligatoire pour votre rôle.", 403)
    if not u["totp_enabled"]:
        raise ApiError("L'authentification à deux facteurs n'est pas activée.", 409)
    if not check_password_hash(u["password_hash"], str(d.get("password", ""))):
        raise ApiError("Mot de passe incorrect.", 400)
    if sec.verify_totp(sec.decrypt_secret(u["totp_secret"]), str(d.get("code", "")), u["totp_last_step"]) is None:
        raise ApiError("Code invalide.", 400)
    db.execute("UPDATE users SET totp_enabled = 0, totp_secret = NULL, totp_last_step = NULL WHERE id = ?",
               (u["id"],))
    audit.log("auth.2fa_disabled", "user", u["id"])
    return {"ok": True}
