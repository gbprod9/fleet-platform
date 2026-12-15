"""API REST versionnée (/api/v1). Chaque module ajoute ses routes au même blueprint."""
from flask import Blueprint

bp = Blueprint("api", __name__, url_prefix="/api/v1")

from . import auth, vehicles, maintenance, repairs, attachments, reports, admin, imports, geotab_api, pep  # noqa: E402,F401
