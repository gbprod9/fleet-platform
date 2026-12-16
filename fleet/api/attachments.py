"""Photos et documents joints aux interventions.

Les images sont validées, réencodées en JPEG (ce qui retire les métadonnées EXIF, dont la
position GPS) et accompagnées d'une miniature. Les PDF sont vérifiés par leur signature.
Les fichiers sont stockés sous un nom aléatoire et servis uniquement via l'API authentifiée.
"""
import hashlib
import io
import os
import re
import secrets

from flask import current_app, g, request, send_file
from PIL import Image, ImageOps, UnidentifiedImageError

# Les photos iPhone sont en HEIC/HEIF par défaut : sans cet ouvreur, Pillow ne peut
# pas les ouvrir et les rejette. Enregistré une seule fois à l'import (ce module
# est aussi utilisé par les photos de véhicule et du PEP). Si pillow-heif est
# absent, l'import échoue silencieusement et l'app garde son comportement d'avant.
try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

from . import bp
from .repairs import can_attach, can_edit, fetch
from .. import audit
from .. import permissions as perm
from .. import security as sec
from ..db import defer_after_commit, get_db
from ..http import ApiError

Image.MAX_IMAGE_PIXELS = 60_000_000
MAX_PER_REPAIR = 40
MAX_SIDE, THUMB_SIDE = 2560, 360
# Formats acceptés : JPEG, PNG, WebP, HEIC/HEIF (photos iPhone) et AVIF (décodé
# par pillow-heif quand il est installé). Tout est réencodé en JPEG ensuite.
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP", "HEIF", "AVIF")


def _path(name):
    return os.path.join(current_app.config["UPLOAD_DIR"], name[:2], name)


def _write(name, data):
    path = _path(name)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def delete_files(rows):
    """Supprime les fichiers du disque, mais seulement si la transaction est validée."""
    names = [n for r in rows for n in (r["stored_name"], r["thumb_name"]) if n]

    def _remove():
        for n in names:
            try:
                os.remove(_path(n))
            except OSError:
                pass
    defer_after_commit(_remove)


def _clean_name(name):
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:120] or None


def _jpeg(im, side, quality):
    im = im.copy()
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _process_image(data):
    try:
        im = Image.open(io.BytesIO(data))
        if im.format not in IMAGE_FORMATS:
            raise ApiError("Format d'image non pris en charge (JPEG, PNG, WebP ou HEIC).", 415)
        im.load()
    except ApiError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise ApiError("Fichier non reconnu : image JPEG, PNG, WebP ou HEIC, ou document PDF attendu.", 415)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        im = bg
    else:
        im = im.convert("RGB")
    return _jpeg(im, MAX_SIDE, 85), _jpeg(im, THUMB_SIDE, 78)


@bp.post("/repairs/<int:rid>/attachments")
@sec.require("attachment.upload_photo", "attachment.upload_document", any_of=True)
def upload(rid):
    u, perms, db = g.user, g.perms, get_db()
    r = fetch(rid)
    if not r:
        raise ApiError("Intervention introuvable", 404)
    if not can_attach(u, perms, r):
        raise ApiError("Ajout de fichiers non autorisé sur cette intervention.", 403, "forbidden")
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
    if db.execute("SELECT COUNT(*) FROM attachments WHERE repair_id = ?", (rid,)).fetchone()[0] >= MAX_PER_REPAIR:
        raise ApiError(f"Limite de {MAX_PER_REPAIR} fichiers par intervention atteinte.", 409)

    token = secrets.token_hex(16)
    if data[:5] == b"%PDF-":
        if "attachment.upload_document" not in perms:
            raise ApiError("Vous ne pouvez pas téléverser de documents.", 403, "forbidden")
        kind, mime, thumb = "document", "application/pdf", None
        stored, thumb_name, payload = token + ".pdf", None, data
    else:
        if "attachment.upload_photo" not in perms:
            raise ApiError("Vous ne pouvez pas téléverser de photos.", 403, "forbidden")
        payload, thumb = _process_image(data)
        kind, mime = "photo", "image/jpeg"
        stored, thumb_name = token + ".jpg", "t_" + token + ".jpg"

    _write(stored, payload)
    try:
        if thumb_name:
            _write(thumb_name, thumb)
        cur = db.execute(
            "INSERT INTO attachments (vehicle_id, repair_id, kind, stored_name, thumb_name, original_name, "
            "mime, size_bytes, sha256, uploaded_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (r["vehicle_id"], rid, kind, stored, thumb_name, _clean_name(f.filename), mime, len(payload),
             hashlib.sha256(payload).hexdigest(), u["id"]))
        audit.log("attachment.upload", "repair", rid,
                  {"attachment_id": cur.lastrowid, "kind": kind, "size": len(payload)})
    except Exception:
        delete_files([{"stored_name": stored, "thumb_name": thumb_name}])
        # La requête échoue : la suppression différée ne s'exécuterait pas, on nettoie immédiatement.
        for n in (stored, thumb_name):
            if n:
                try:
                    os.remove(_path(n))
                except OSError:
                    pass
        raise
    return {"id": cur.lastrowid, "kind": kind}, 201


def _get(aid):
    scope, params = perm.vehicle_scope(g.user, g.perms)
    row = get_db().execute(
        f"SELECT a.*, r.status AS repair_status, r.mechanic_id FROM attachments a "
        f"JOIN vehicles v ON v.id = a.vehicle_id LEFT JOIN repairs r ON r.id = a.repair_id "
        f"WHERE a.id = ? AND {scope}", [aid] + params).fetchone()
    if not row:
        raise ApiError("Fichier introuvable", 404)
    return row


def _send(row, name, as_attachment):
    path = _path(name)
    if not os.path.isfile(path):
        raise ApiError("Fichier introuvable", 404)
    resp = send_file(path, mimetype=row["mime"] if not name.startswith("t_") else "image/jpeg",
                     as_attachment=as_attachment, download_name=row["original_name"] or name)
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


@bp.get("/attachments/<int:aid>/file")
@sec.require("attachment.view")
def attachment_file(aid):
    row = _get(aid)
    return _send(row, row["stored_name"], as_attachment=row["kind"] == "document")


@bp.get("/attachments/<int:aid>/thumb")
@sec.require("attachment.view")
def attachment_thumb(aid):
    row = _get(aid)
    if not row["thumb_name"]:
        raise ApiError("Aucune miniature", 404)
    return _send(row, row["thumb_name"], as_attachment=False)


@bp.delete("/attachments/<int:aid>")
@sec.require("attachment.delete_own", "attachment.delete_any", any_of=True)
def attachment_delete(aid):
    u, perms, db = g.user, g.perms, get_db()
    row = _get(aid)
    allowed = "attachment.delete_any" in perms or (
        "attachment.delete_own" in perms and row["uploaded_by"] == u["id"] and row["repair_status"] != "validated")
    if not allowed:
        raise ApiError("Suppression non autorisée.", 403, "forbidden")
    db.execute("DELETE FROM attachments WHERE id = ?", (aid,))
    delete_files([row])
    audit.log("attachment.delete", "repair", row["repair_id"],
              {"attachment_id": aid, "name": row["original_name"], "sha256": row["sha256"]})
    return {"ok": True}
