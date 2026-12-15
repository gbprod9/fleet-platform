"""Accès à la base de données et migrations.

Toute la persistance passe par ce module : le moteur (SQLite aujourd'hui) est isolé ici.
Les migrations sont des fichiers SQL numérotés dans fleet/migrations/, appliqués une seule fois.
"""
import glob
import os
import sqlite3

from flask import g, current_app

try:  # verrou entre processus (Linux/macOS)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations")


def connect(path):
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def migrate(path, lock_path=None):
    """Applique les migrations manquantes. Sûr si plusieurs processus démarrent en même temps."""
    lock = None
    if fcntl and lock_path:
        lock = open(lock_path, "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.commit()
        applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        for file in sorted(glob.glob(os.path.join(MIGRATIONS_DIR, "*.sql"))):
            version = os.path.splitext(os.path.basename(file))[0]
            if version in applied:
                continue
            with open(file, encoding="utf-8") as f:
                sql = f.read()
            try:
                conn.executescript(
                    f"BEGIN;\n{sql}\nINSERT INTO schema_migrations(version) VALUES ('{version}');\nCOMMIT;"
                )
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        return conn
    finally:
        if lock:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()


# ------------------------------------------------------------ requête Flask
def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DB_PATH"])
    return g.db


def defer_after_commit(fn):
    """Exécute fn() seulement si la requête réussit (ex. suppression de fichiers)."""
    g.setdefault("after_commit", []).append(fn)


def init_app(app):
    @app.after_request
    def _commit(resp):
        db = g.pop("db", None)
        if db is not None:
            try:
                if resp.status_code < 400:
                    db.commit()
                    for fn in g.pop("after_commit", []):
                        fn()
                else:
                    db.rollback()
            finally:
                db.close()
        return resp

    @app.teardown_appcontext
    def _close(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.rollback()
            db.close()
