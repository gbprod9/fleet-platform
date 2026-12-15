"""Plateforme de gestion de flotte : fabrique de l'application Flask."""
import os

from flask import Flask, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from . import config as cfg
from . import db as dbm
from . import pep_templates
from . import permissions, security
from .http import register_error_handlers

__version__ = "2.4.0"


def create_app(overrides=None):
    conf = cfg.load()
    if overrides:
        conf.update(overrides)

    app = Flask(__name__, static_folder=os.path.join(conf["BASE"], "static"), static_url_path="/static")
    app.config.update(conf)
    app.config.update(
        SESSION_COOKIE_NAME="fleet_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=conf["COOKIE_SECURE"],
        MAX_CONTENT_LENGTH=(conf["MAX_UPLOAD_MB"] + 1) * 1024 * 1024,
    )
    if conf["PROXY_HOPS"] > 0:  # derrière un proxy inverse de confiance : adresses IP et schéma réels
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=conf["PROXY_HOPS"], x_proto=conf["PROXY_HOPS"],
                                x_host=conf["PROXY_HOPS"])

    os.makedirs(conf["UPLOAD_DIR"], mode=0o700, exist_ok=True)
    conn = dbm.migrate(conf["DB_PATH"], os.path.join(conf["DATA_DIR"], ".migrate.lock"))
    permissions.sync(conn)
    pep_templates.sync_templates(conn)
    conn.close()

    dbm.init_app(app)
    security.init_app(app)
    register_error_handlers(app)

    from .api import bp
    app.register_blueprint(bp)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok", version=__version__)

    return app
