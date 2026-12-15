"""Erreurs API, validation des entrées et pagination."""
from datetime import date

from flask import current_app, jsonify, request
from werkzeug.exceptions import HTTPException

_HTTP_MESSAGES = {
    400: "Requête invalide",
    404: "Ressource introuvable",
    405: "Méthode non autorisée",
    413: "Fichier trop volumineux",
    415: "Type de contenu non pris en charge",
    429: "Trop de requêtes",
}


class ApiError(Exception):
    def __init__(self, msg, status=400, code=None, extra=None):
        super().__init__(msg)
        self.msg, self.status, self.code, self.extra = msg, status, code, extra


def register_error_handlers(app):
    def _json(msg, status, code=None, extra=None):
        payload = {"error": msg}
        if code:
            payload["code"] = code
        if extra:
            payload.update(extra)
        return jsonify(payload), status

    @app.errorhandler(ApiError)
    def _api(e):
        return _json(e.msg, e.status, e.code, e.extra)

    @app.errorhandler(Exception)
    def _any(e):
        if isinstance(e, HTTPException):
            if request.path.startswith("/api/"):
                return _json(_HTTP_MESSAGES.get(e.code, e.name), e.code)
            return e
        app.logger.exception("Erreur non gérée")
        if request.path.startswith("/api/"):
            return _json("Erreur interne du serveur", 500)
        return "Erreur interne du serveur", 500


# ------------------------------------------------------------- validation
def body():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        raise ApiError("Corps JSON invalide")
    return d


def s(d, key, maxlen=200, required=False):
    v = d.get(key)
    if v is None or str(v).strip() == "":
        if required:
            raise ApiError(f"Champ requis : {key}")
        return None
    v = str(v).strip()
    if len(v) > maxlen:
        raise ApiError(f"Champ trop long : {key} ({maxlen} caractères max)")
    return v


def num(d, key, required=False, default=None, integer=False, minimum=0, maximum=1e9):
    v = d.get(key)
    if v is None or v == "":
        if required:
            raise ApiError(f"Champ requis : {key}")
        return default
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        raise ApiError(f"Nombre invalide : {key}")
    if x != x or x < minimum or x > maximum:
        raise ApiError(f"Valeur hors limites : {key}")
    return int(x) if integer else x


def cents(d, key, default=0):
    v = d.get(key)
    if v is None or v == "":
        return default
    try:
        x = round(float(v) * 100)
    except (TypeError, ValueError, OverflowError):
        raise ApiError(f"Montant invalide : {key}")
    if x < 0 or x > 10 ** 11:
        raise ApiError(f"Montant hors limites : {key}")
    return int(x)


def day(d, key, required=False, default=None):
    v = s(d, key, 10, required)
    if v is None:
        return default
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ApiError(f"Date invalide : {key} (format AAAA-MM-JJ)")
    return v


def choice(d, key, options, default=None):
    v = s(d, key, 40)
    if v is None:
        return default
    if v not in options:
        raise ApiError(f"Valeur invalide : {key}")
    return v


def money(cents_value):
    return round((cents_value or 0) / 100.0, 2)


def like(q):
    """Motif LIKE sûr (échappe % et _), à utiliser avec ESCAPE '\\'."""
    q = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q}%"


# -------------------------------------------------------------- pagination
def page_args():
    conf = current_app.config
    try:
        page = max(1, int(request.args.get("page", 1)))
        per = int(request.args.get("per_page", conf["PAGE_SIZE"]))
    except ValueError:
        raise ApiError("Paramètres de pagination invalides")
    per = max(1, min(per, conf["PAGE_SIZE_MAX"]))
    return page, per, (page - 1) * per


def page_out(items, total, page, per):
    return {"items": items, "total": total, "page": page, "per_page": per,
            "pages": max(1, -(-total // per))}
