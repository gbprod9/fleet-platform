"""Commandes d'administration.

    python manage.py create-admin [--username admin]   crée un administrateur (mot de passe temporaire affiché)
    python manage.py backup CHEMIN.db                  sauvegarde cohérente de la base (même en cours d'utilisation)
    python manage.py seed-demo [--vehicles 520]        données fictives pour essai (jamais en production)
"""
import argparse
import os
import secrets
import random
import sqlite3
import sys
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from fleet import create_app
from fleet import db as dbm
from fleet import security as sec
from fleet.security import now_iso

DEMO_PASSWORD = os.environ.get("FLEET_DEMO_PASSWORD") or ("Demo!" + secrets.token_urlsafe(9) + "7a")


def cmd_create_admin(app, args):
    conn = dbm.connect(app.config["DB_PATH"])
    try:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (args.username,)).fetchone():
            sys.exit(f"L'utilisateur « {args.username} » existe déjà.")
        with app.app_context():
            pw = os.environ.get("ADMIN_PASSWORD") or sec.generate_temp_password()
            problem = sec.validate_password(pw, args.username)
        if problem:
            sys.exit(problem)
        conn.execute(
            "INSERT INTO users (username, full_name, role, password_hash, must_change_password, password_changed_at) "
            "VALUES (?, ?, 'admin', ?, 1, ?)", (args.username, args.full_name, generate_password_hash(pw), now_iso()))
        conn.commit()
    finally:
        conn.close()
    print(f"Administrateur créé.\n  identifiant : {args.username}\n  mot de passe temporaire : {pw}")
    print("  Le mot de passe devra être changé à la première connexion. Notez-le maintenant.")


def cmd_backup(app, args):
    if os.path.exists(args.path):
        sys.exit("Le fichier de destination existe déjà.")
    src = sqlite3.connect(app.config["DB_PATH"])
    dst = sqlite3.connect(args.path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.chmod(args.path, 0o600)
    print(f"Sauvegarde écrite : {args.path}")
    print("Pensez à sauvegarder aussi le dossier des photos :", app.config["UPLOAD_DIR"])


def cmd_seed_demo(app, args):
    if app.config["ENV"] == "production":
        sys.exit("seed-demo est refusé en production (FLEET_ENV=production). Utilisez une base d'essai avec FLEET_ENV=development.")
    conn = dbm.connect(app.config["DB_PATH"])
    if conn.execute("SELECT 1 FROM vehicles").fetchone():
        conn.close()
        sys.exit("Des véhicules existent déjà : démo ignorée.")
    rnd = random.Random(42)
    today = date.today()
    pw = generate_password_hash(DEMO_PASSWORD, method="pbkdf2:sha256:1000")

    depots = [("Montréal", 45.50, -73.57), ("Québec", 46.81, -71.21), ("Toronto", 43.65, -79.38)]
    for name, _, _ in depots:
        conn.execute("INSERT INTO depots (name) VALUES (?)", (name,))
    depot_ids = [r[0] for r in conn.execute("SELECT id FROM depots ORDER BY id")]

    makes = [("truck", "Freightliner", "M2 106"), ("truck", "Kenworth", "T680"), ("truck", "Volvo", "VNL 760"),
             ("truck", "Peterbilt", "579"), ("trailer", "Manac", "Fourgon 53"),
             ("heavy_equipment", "Caterpillar", "320 GC"), ("heavy_equipment", "Komatsu", "PC210"),
             ("car", "Ford", "F-150")]
    prefix = {"truck": "C", "trailer": "R", "heavy_equipment": "M", "car": "A"}
    n = args.vehicles
    rows = []
    for i in range(1, n + 1):
        kind, make, model = rnd.choice(makes)
        di = rnd.randrange(len(depots))
        _, lat0, lon0 = depots[di]
        km = 0 if kind == "trailer" else rnd.randint(2000, 780000)
        rows.append((f"{prefix[kind]}-{i:04d}", kind, make, model, rnd.randint(2012, 2026),
                     f"{rnd.choice('ABCDEFGHJK')}{rnd.randint(100, 999)} {rnd.choice('LMNPRST')}{rnd.randint(10, 99)}",
                     depot_ids[di], rnd.choices(["active", "in_repair", "retired"], [88, 9, 3])[0], km,
                     round(lat0 + rnd.uniform(-0.4, 0.4), 5), round(lon0 + rnd.uniform(-0.5, 0.5), 5)))
    conn.executemany(
        "INSERT INTO vehicles (unit, kind, make, model, year, plate, depot_id, status, odometer_km, last_lat, "
        "last_lon, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))", rows)
    vehicles = conn.execute("SELECT id, kind, depot_id, odometer_km FROM vehicles ORDER BY id").fetchall()

    people = [("gerant.mtl", "Sophie Tremblay", "manager", depot_ids[0]),
              ("gerant.qc", "Mathieu Lavoie", "manager", depot_ids[1]),
              ("gerant.tor", "Daniel Wright", "manager", depot_ids[2])]
    for i, (nm, d) in enumerate([("Marc Gagnon", 0), ("Luc Bouchard", 0), ("Éric Pelletier", 1),
                                 ("Nadia Fortin", 1), ("Kevin Brown", 2), ("Priya Shah", 2)], 1):
        people.append((f"meca{i}", nm, "mechanic", depot_ids[d]))
    drivers = [v for v in vehicles if v["kind"] == "truck"][:12]
    for i, v in enumerate(drivers, 1):
        people.append((f"chauffeur{i}", f"Chauffeur {i}", "driver", v["depot_id"], v["id"]))
    for p in people:
        conn.execute(
            "INSERT INTO users (username, full_name, role, password_hash, depot_id, vehicle_id) "
            "VALUES (?, ?, ?, ?, ?, ?)", (p[0], p[1], p[2], pw, p[3], p[4] if len(p) > 4 else None))
    mech = {r["depot_id"]: [] for r in conn.execute("SELECT DISTINCT depot_id FROM users WHERE role='mechanic'")}
    for r in conn.execute("SELECT id, depot_id FROM users WHERE role = 'mechanic'"):
        mech[r["depot_id"]].append(r["id"])
    manager_id = conn.execute("SELECT id FROM users WHERE username = 'gerant.mtl'").fetchone()[0]

    titles = {
        "repair": ["Remplacement plaquettes de frein", "Réparation fuite hydraulique", "Remplacement alternateur",
                   "Réfection turbo", "Remplacement pneus", "Réparation climatisation", "Diagnostic moteur",
                   "Remplacement embrayage", "Réparation système d'échappement"],
        "maintenance": ["Changement d'huile et filtres", "Graissage châssis", "Entretien préventif 50 000 km"],
        "inspection": ["Inspection annuelle", "Inspection avant départ"],
    }
    reps = []
    for v in vehicles:
        for _ in range(rnd.choice([0, 1, 2, 3, 4, 6, 9])):
            kind = rnd.choices(["repair", "maintenance", "inspection"], [50, 38, 12])[0]
            ago = rnd.randint(1, 700)
            status = "validated" if ago > 30 else rnd.choice(["planned", "in_progress", "done", "validated"])
            m = rnd.choice(mech[v["depot_id"]]) if v["depot_id"] in mech else None
            external = None if rnd.random() > 0.12 else rnd.choice(["Garage Diesel Plus", "Pneus Express"])
            labor = 0 if kind == "inspection" and rnd.random() < .6 else rnd.randint(8000, 90000)
            parts = 0 if kind == "inspection" else rnd.randint(0, 450000)
            reps.append((v["id"], kind, rnd.choice(titles[kind]), status, (today - timedelta(days=ago)).isoformat(),
                         max(0, v["odometer_km"] - ago * rnd.randint(40, 300)), None if external else m, external,
                         labor, parts, manager_id))
    conn.executemany(
        "INSERT INTO repairs (vehicle_id, kind, title, status, repair_date, odometer_km, mechanic_id, vendor, "
        "labor_cents, parts_cents, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", reps)

    plans = []
    for v in vehicles:
        if v["kind"] == "trailer":
            plans.append((v["id"], "Inspection des freins et des essieux", None, 180, None,
                          (today - timedelta(days=rnd.randint(0, 220))).isoformat()))
            continue
        last = max(0, v["odometer_km"] - rnd.randint(0, 22000))
        plans.append((v["id"], "Changement d'huile et filtres", 15000, 180, last,
                      (today - timedelta(days=rnd.randint(0, 200))).isoformat()))
        if v["kind"] == "truck":
            plans.append((v["id"], "Inspection des freins", 60000, 365, max(0, v["odometer_km"] - rnd.randint(0, 70000)),
                          (today - timedelta(days=rnd.randint(0, 400))).isoformat()))
    conn.executemany(
        "INSERT INTO maintenance_plans (vehicle_id, task, interval_km, interval_days, last_done_km, last_done_date) "
        "VALUES (?, ?, ?, ?, ?, ?)", plans)
    conn.commit()
    conn.close()
    print(f"Démo créée : {n} véhicules, {len(reps)} interventions, {len(plans)} plans d'entretien.")
    print(f"Comptes (mot de passe {DEMO_PASSWORD}) : gerant.mtl, meca1, chauffeur1 ... Créez l'admin avec create-admin.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-admin")
    p.add_argument("--username", default="admin")
    p.add_argument("--full-name", default="Administrateur")
    p = sub.add_parser("backup")
    p.add_argument("path")
    p = sub.add_parser("seed-demo")
    p.add_argument("--vehicles", type=int, default=520)
    args = ap.parse_args()
    app = create_app()
    {"create-admin": cmd_create_admin, "backup": cmd_backup, "seed-demo": cmd_seed_demo}[args.cmd](app, args)


if __name__ == "__main__":
    main()
