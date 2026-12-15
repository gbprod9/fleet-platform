"""Lanceur Windows de la plateforme de gestion de flotte.

Double-cliquer sur fleet-platform.exe demarre l'application en local
(HTTP sur 127.0.0.1 uniquement, sans internet) et ouvre le navigateur.

Comportement :
- Les donnees (base SQLite, photos, cle secrete) vivent dans un dossier
  ``data`` a cote de l'executable, ou dans %APPDATA%\\FleetPlatform\\data
  si le dossier de l'executable n'est pas inscriptible.
- Au premier lancement (aucun utilisateur en base), un compte admin est
  cree avec un mot de passe temporaire affiche dans la console et ecrit
  dans ``premier-lancement-mot-de-passe.txt`` a cote de l'executable.
  Le mot de passe doit etre change a la premiere connexion (l'application
  l'exige).
- Le serveur est waitress (gunicorn ne fonctionne pas sur Windows).
- Arreter avec Ctrl+C dans cette fenetre.

Usage : fleet-platform.exe [--port 8000] [--data-dir CHEMIN] [--no-browser]
"""
import argparse
import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

DEFAULT_PORT = 8000


def _console_utf8():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


def base_dir():
    """Dossier de l'executable (gele) ou racine du depot (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _writable(directory):
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def pick_data_dir(explicit=None):
    """Dossier des donnees : explicite, sinon ``data`` a cote de
    l'executable, sinon %APPDATA%/FleetPlatform/data."""
    if explicit:
        path = Path(explicit).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path
    local = base_dir() / "data"
    if _writable(local):
        return local
    appdata = os.environ.get("APPDATA")
    if appdata:
        fallback = Path(appdata) / "FleetPlatform" / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    local.mkdir(parents=True, exist_ok=True)
    return local


def pick_port(preferred=DEFAULT_PORT):
    """Port libre : le port prefere, sinon 8001..8019, sinon un port
    attribue par le systeme."""
    for port in [preferred] + list(range(preferred + 1, preferred + 20)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ensure_admin(app):
    """Cree l'admin au premier lancement. Retourne le mot de passe
    temporaire, ou None si un utilisateur existe deja."""
    from werkzeug.security import generate_password_hash

    from fleet import db as dbm
    from fleet import security as sec
    from fleet.security import now_iso

    conn = dbm.connect(app.config["DB_PATH"])
    try:
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
            return None
        with app.app_context():
            pw = sec.generate_temp_password()
            problem = sec.validate_password(pw, "admin")
        if problem:
            raise SystemExit(f"Mot de passe temporaire invalide : {problem}")
        conn.execute(
            "INSERT INTO users (username, full_name, role, password_hash,"
            " must_change_password, password_changed_at)"
            " VALUES (?, ?, 'admin', ?, 1, ?)",
            ("admin", "Administrateur", generate_password_hash(pw), now_iso()))
        conn.commit()
        return pw
    finally:
        conn.close()


def write_password_file(password):
    """Ecrit le mot de passe temporaire a cote de l'executable (ou dans
    le dossier des donnees si ce n'est pas possible)."""
    name = "premier-lancement-mot-de-passe.txt"
    for folder in (base_dir(), Path(os.environ.get("FLEET_DATA_DIR", "."))):
        try:
            path = folder / name
            path.write_text(
                "Plateforme de gestion de flotte - premier lancement\n\n"
                "Identifiant : admin\n"
                f"Mot de passe temporaire : {password}\n\n"
                "Ce mot de passe doit etre change a la premiere connexion.\n"
                "Supprimez ce fichier apres l'avoir note.\n",
                encoding="utf-8")
            return path
        except OSError:
            continue
    return None


def open_browser_when_ready(url, timeout=15):
    """Ouvre le navigateur des que l'application repond."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "healthz", timeout=2) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.5)
    webbrowser.open(url)


def main(argv=None):
    _console_utf8()
    parser = argparse.ArgumentParser(
        description="Plateforme de gestion de flotte (version Windows, hors ligne).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help="port local (par defaut : 8000)")
    parser.add_argument("--data-dir", default=None,
                        help="dossier des donnees (par defaut : data a cote de l'exe)")
    parser.add_argument("--no-browser", action="store_true",
                        help="ne pas ouvrir le navigateur automatiquement")
    args = parser.parse_args(argv)

    data_dir = pick_data_dir(args.data_dir)
    os.environ["FLEET_DATA_DIR"] = str(data_dir)
    # HTTP local uniquement : le cookie de session ne doit pas exiger HTTPS.
    os.environ["COOKIE_SECURE"] = "0"
    os.environ.setdefault("FLEET_ENV", "production")

    # Depuis les sources, le paquet fleet est a la racine du depot.
    repo_root = str(base_dir())
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from fleet import create_app

    app = create_app()
    temp_password = ensure_admin(app)
    port = pick_port(args.port)
    url = f"http://127.0.0.1:{port}/"

    print("=" * 60)
    print("Plateforme de gestion de flotte - version Windows")
    print("=" * 60)
    print(f"Adresse : {url}")
    print(f"Donnees : {data_dir}")
    print("Arreter le serveur : Ctrl+C dans cette fenetre.")
    if temp_password:
        print("-" * 60)
        print("PREMIER LANCEMENT - notez ces identifiants :")
        print("  Identifiant : admin")
        print(f"  Mot de passe temporaire : {temp_password}")
        print("  Le mot de passe devra etre change a la premiere connexion.")
        pw_file = write_password_file(temp_password)
        if pw_file:
            print(f"  (aussi ecrit dans {pw_file.name})")
        print("-" * 60)
    print("=" * 60, flush=True)

    if not args.no_browser:
        threading.Thread(target=open_browser_when_ready, args=(url,),
                         daemon=True).start()
    from waitress import serve

    try:
        serve(app, host="127.0.0.1", port=port, threads=4)
    except KeyboardInterrupt:
        print("\nServeur arrete. A bientot.")
        return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        print("\nL'application n'a pas pu demarrer. Appuyez sur Entree pour fermer.")
        try:
            input()
        except EOFError:
            pass
        sys.exit(1)
