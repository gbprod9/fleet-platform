# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller : un seul fichier fleet-platform.exe (Windows).

Construit avec :  pyinstaller --noconfirm --clean windows/fleet-platform.spec
(ou windows/build-windows.bat). A executer sur Windows, depuis la racine
du depot. Sortie : dist/fleet-platform.exe.

Fichiers embarques dans l'exe :
- static/ : l'interface web (index.html, js, css, Leaflet local).
- fleet/migrations/*.sql : les migrations sont lues depuis le disque au
  demarrage (glob sur le dossier du paquet), elles doivent donc etre
  presentes dans le paquet gele.
Les donnees (base SQLite, photos, cle secrete) ne sont PAS dans l'exe :
elles vivent dans le dossier data a cote de l'executable (voir
windows/launcher.py), donc une mise a jour de l'exe ne touche pas aux
donnees.
"""
import os

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

waitress_datas, waitress_binaries, waitress_hidden = collect_all("waitress")

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=waitress_binaries,
    datas=waitress_datas + [
        (os.path.join(ROOT, "static"), "static"),
        (os.path.join(ROOT, "fleet", "migrations"), os.path.join("fleet", "migrations")),
    ],
    hiddenimports=waitress_hidden + [
        "flask",
        "werkzeug",
        "jinja2",
        "markupsafe",
        "click",
        "blinker",
        "PIL",
        "segno",
        "cryptography",
        "sqlite3",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="fleet-platform",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
