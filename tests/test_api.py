"""Tests de l'API : python -m unittest discover -s tests -t . -v"""
import csv
import io
import os
import sqlite3
import tempfile
import time
import unittest
import urllib.parse
import warnings
from argparse import Namespace
from unittest import mock

warnings.simplefilter("ignore", ResourceWarning)  # fichiers non refermés par le client de test

_TMP = tempfile.mkdtemp()
os.environ.update(FLEET_DATA_DIR=_TMP, FLEET_ENV="development", MAX_UPLOAD_MB="1",
                  ADMIN_PASSWORD="Adm!nPass-2026x")
for _k in ("GEOTAB_MODE", "GEOTAB_DATABASE", "GEOTAB_USER", "GEOTAB_PASSWORD", "REQUIRE_2FA_ROLES"):
    os.environ.pop(_k, None)

import manage  # noqa: E402
from PIL import Image  # noqa: E402
from flask import request  # noqa: E402
from fleet import create_app  # noqa: E402
from fleet import security as sec  # noqa: E402
from fleet.http import ApiError  # noqa: E402

H = {"X-Requested-With": "fleet"}
DEMO = manage.DEMO_PASSWORD
STRONG = "Str0ng!Passw0rd#1"
APP = create_app()


def req(client, method, path, json=None, **kw):
    return getattr(client, method)("/api/v1" + path, json=json, headers=H, **kw)


def login(username, password=DEMO, otp=None):
    c = APP.test_client()
    data = {"username": username, "password": password}
    if otp:
        data["otp"] = otp
    r = req(c, "post", "/auth/login", data)
    assert r.status_code == 200, (username, r.get_json())
    return c


def sql(query, params=()):
    conn = sqlite3.connect(APP.config["DB_PATH"])
    try:
        cur = conn.execute(query, params)
        conn.commit()
        return cur.fetchall()
    finally:
        conn.close()


def jpeg(size=(800, 600), exif=False):
    im = Image.new("RGB", size, (200, 30, 30))
    buf = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "AppareilTest"
        ex[0x0132] = "2026:01:01 10:00:00"
        im.save(buf, "JPEG", exif=ex)
    else:
        im.save(buf, "JPEG")
    return buf.getvalue()


try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HAVE_HEIF = True
except ImportError:
    HAVE_HEIF = False


def heic(size=(800, 600), exif=False):
    """Vrai fichier HEIC (photos iPhone), avec EXIF si demandé."""
    im = Image.new("RGB", size, (30, 120, 200))
    buf = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "Apple"
        ex[0x0110] = "iPhone 15"
        ex[0x0132] = "2026:12:16 22:10:00"
        im.save(buf, "HEIF", exif=ex)
    else:
        im.save(buf, "HEIF")
    return buf.getvalue()


def avif(size=(800, 600)):
    im = Image.new("RGB", size, (10, 200, 90))
    buf = io.BytesIO()
    im.save(buf, "AVIF")
    return buf.getvalue()


def upload(client, rid, data, name="photo.jpg"):
    return client.post(f"/api/v1/repairs/{rid}/attachments", headers=H,
                       data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not getattr(Base, "ready", False):
            sql("DELETE FROM users")
            manage.cmd_create_admin(APP, Namespace(username="admin", full_name="Administrateur"))
            sql("UPDATE users SET must_change_password = 0 WHERE username = 'admin'")
            manage.cmd_seed_demo(APP, Namespace(vehicles=120))
            Base.ready = True
        sql("DELETE FROM ip_rate_limits")
        cls.admin = login("admin", "Adm!nPass-2026x")
        cls.mgr = login("gerant.mtl")
        cls.qc = login("gerant.qc")
        cls.meca1 = login("meca1")
        cls.meca2 = login("meca2")
        cls.drv = login("chauffeur1")
        cls.depots = {d["name"]: d["id"] for d in req(cls.admin, "get", "/depots").get_json()["items"]}
        cls.mtl_vehicle = cls._vehicle(depot="Montréal", kind="truck")
        cls.qc_vehicle = cls._vehicle(depot="Québec", kind="truck")

    def setUp(self):
        sql("DELETE FROM ip_rate_limits")

    @classmethod
    def _vehicle(cls, depot, kind):
        r = req(cls.admin, "get", f"/vehicles?depot_id={cls.depots[depot]}&kind={kind}&status=active&per_page=5")
        return r.get_json()["items"][0]["id"]

    @classmethod
    def make_user(cls, username, role, **extra):
        r = req(cls.admin, "post", "/users", {"username": username, "full_name": username.title(), "role": role,
                                              "password": STRONG, **extra})
        assert r.status_code == 201, r.get_json()
        uid = r.get_json()["id"]
        sql("UPDATE users SET must_change_password = 0 WHERE id = ?", (uid,))
        return uid

    def new_repair(self, client, vehicle_id, **extra):
        r = req(client, "post", "/repairs", {"vehicle_id": vehicle_id, "title": "Test", **extra})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]


class TestAccess(Base):
    def test_auth_required_and_csrf(self):
        c = APP.test_client()
        self.assertEqual(c.get("/api/v1/vehicles").status_code, 401)
        r = c.post("/api/v1/auth/login", json={"username": "admin", "password": "x"})
        self.assertEqual(r.status_code, 403)

    def test_security_headers_and_health(self):
        r = APP.test_client().get("/")
        self.assertEqual(r.status_code, 200)
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("'unsafe-inline'", csp.split("style-src-attr")[0])
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(APP.test_client().get("/healthz").get_json()["status"], "ok")

    def test_driver_scope(self):
        items = req(self.drv, "get", "/vehicles").get_json()["items"]
        self.assertEqual(len(items), 1)
        self.assertNotIn("total_cost", items[0])
        other = self.qc_vehicle if items[0]["id"] != self.qc_vehicle else self.mtl_vehicle
        self.assertEqual(req(self.drv, "get", f"/vehicles/{other}").status_code, 404)
        self.assertEqual(req(self.drv, "get", "/repairs").status_code, 403)
        self.assertEqual(req(self.drv, "get", "/reports/summary").status_code, 403)
        self.assertEqual(req(self.drv, "post", "/vehicles", {"unit": "X"}).status_code, 403)
        hist = req(self.drv, "get", f"/vehicles/{items[0]['id']}/repairs").get_json()["items"]
        for r in hist:
            self.assertNotIn("total_cost", r)

    def test_driver_reports_problem_with_photo(self):
        r = req(self.drv, "post", "/repairs/report", {"title": "Bruit au freinage"})
        self.assertEqual(r.status_code, 201)
        rid = r.get_json()["id"]
        self.assertEqual(upload(self.drv, rid, jpeg()).status_code, 201)
        detail = req(self.drv, "get", f"/repairs/{rid}").get_json()
        self.assertEqual(detail["status"], "reported")
        self.assertEqual(len(detail["attachments"]), 1)
        self.assertFalse(detail["can_edit"])
        self.assertEqual(req(self.drv, "put", f"/repairs/{rid}", {"title": "x"}).status_code, 403)
        # le chauffeur ne peut pas joindre de fichier à une réparation qui n'est pas la sienne
        mine = req(self.drv, "get", "/vehicles").get_json()["items"][0]["id"]
        foreign = self.new_repair(self.mgr, self.mtl_vehicle if mine != self.mtl_vehicle else self.qc_vehicle) \
            if False else self.new_repair(self.admin, self.qc_vehicle)
        self.assertEqual(upload(self.drv, foreign, jpeg()).status_code, 404)

    def test_mechanic_entry_only(self):
        # un mécanicien saisit, mais ne gère rien d'autre
        for path in ("/reports/summary", "/reports/costs", "/users", "/audit", "/roles"):
            self.assertEqual(req(self.meca1, "get", path).status_code, 403, path)
        self.assertEqual(req(self.meca1, "post", "/vehicles", {"unit": "ZZ-1"}).status_code, 403)
        self.assertEqual(req(self.meca1, "put", f"/vehicles/{self.mtl_vehicle}", {"notes": "x"}).status_code, 403)
        self.assertEqual(req(self.meca1, "post", "/geotab/sync").status_code, 403)
        rid = self.new_repair(self.meca1, self.mtl_vehicle, labor_cost=100, parts_cost=50.25, status="done",
                              mechanic_id=999999)
        d = req(self.meca1, "get", f"/repairs/{rid}").get_json()
        self.assertEqual(d["mechanic_name"], "Marc Gagnon")  # attribué à soi-même quoi qu'il envoie
        self.assertEqual(d["total_cost"], 150.25)
        self.assertEqual(req(self.meca1, "post", f"/repairs/{rid}/validate").status_code, 403)
        self.assertEqual(req(self.meca1, "delete", f"/repairs/{rid}").status_code, 403)
        # les coûts des autres ne sont pas visibles
        for it in req(self.meca1, "get", "/repairs?per_page=200").get_json()["items"]:
            if it["mechanic_id"] != d["mechanic_id"]:
                self.assertNotIn("total_cost", it)
        # ne voit pas les véhicules d'un autre dépôt
        self.assertEqual(req(self.meca1, "get", f"/vehicles/{self.qc_vehicle}").status_code, 404)
        # ne peut pas modifier l'intervention d'un collègue
        other = self.new_repair(self.meca2, self.mtl_vehicle)
        self.assertEqual(req(self.meca1, "put", f"/repairs/{other}", {"title": "piraté"}).status_code, 403)

    def test_manager_scope_and_limits(self):
        for path in ("/users", "/audit", "/roles"):
            self.assertEqual(req(self.mgr, "get", path).status_code, 403, path)
        self.assertEqual(req(self.mgr, "get", f"/vehicles/{self.qc_vehicle}").status_code, 404)
        self.assertEqual(req(self.mgr, "get", f"/vehicles/{self.mtl_vehicle}").status_code, 200)
        self.assertEqual(req(self.mgr, "post", "/depots", {"name": "Nouveau"}).status_code, 403)
        # le gérant corrige l'intervention d'un mécanicien
        rid = self.new_repair(self.meca1, self.mtl_vehicle, status="in_progress")
        self.assertEqual(req(self.mgr, "put", f"/repairs/{rid}", {"title": "Titre corrigé", "labor_cost": 80}).status_code, 200)
        self.assertEqual(req(self.mgr, "get", f"/repairs/{rid}").get_json()["title"], "Titre corrigé")
        self.assertEqual(req(self.mgr, "delete", f"/repairs/{rid}").status_code, 403)

    def test_validation_workflow(self):
        rid = self.new_repair(self.meca1, self.mtl_vehicle, status="done")
        self.assertEqual(req(self.mgr, "post", f"/repairs/{rid}/validate").status_code, 200)
        self.assertEqual(req(self.meca1, "put", f"/repairs/{rid}", {"title": "x"}).status_code, 403)
        self.assertEqual(req(self.mgr, "put", f"/repairs/{rid}", {"title": "x"}).status_code, 403)
        self.assertEqual(req(self.mgr, "post", f"/repairs/{rid}/reopen").status_code, 403)
        self.assertEqual(req(self.admin, "put", f"/repairs/{rid}", {"title": "Correction admin"}).status_code, 200)
        self.assertEqual(req(self.admin, "post", f"/repairs/{rid}/reopen").status_code, 200)
        self.assertEqual(req(self.admin, "get", f"/repairs/{rid}").get_json()["status"], "done")
        # impossible de valider via la modification directe
        self.assertEqual(req(self.admin, "put", f"/repairs/{rid}", {"status": "validated"}).status_code, 400)
        actions = [a["action"] for a in req(self.admin, "get", f"/audit?entity=repair&entity_id={rid}").get_json()["items"]]
        for a in ("repair.create", "repair.validate", "repair.update", "repair.reopen"):
            self.assertIn(a, actions)

    def test_admin_deletes_repair_and_files(self):
        rid = self.new_repair(self.meca1, self.mtl_vehicle)
        aid = upload(self.meca1, rid, jpeg()).get_json()["id"]
        name = sql("SELECT stored_name FROM attachments WHERE id = ?", (aid,))[0][0]
        path = os.path.join(APP.config["UPLOAD_DIR"], name[:2], name)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(req(self.admin, "delete", f"/repairs/{rid}").status_code, 200)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(req(self.admin, "get", f"/repairs/{rid}").status_code, 404)

    def test_audit_log_is_append_only(self):
        with self.assertRaises(sqlite3.IntegrityError):
            sql("UPDATE audit_log SET action = 'x'")
        with self.assertRaises(sqlite3.IntegrityError):
            sql("DELETE FROM audit_log")


class TestAuth(Base):
    def test_lockout_and_unlock(self):
        uid = self.make_user("verrou1", "mechanic")
        c = APP.test_client()
        for _ in range(5):
            r = req(c, "post", "/auth/login", {"username": "verrou1", "password": "mauvais"})
            self.assertEqual(r.status_code, 401)
        r = req(c, "post", "/auth/login", {"username": "verrou1", "password": STRONG})
        self.assertEqual(r.status_code, 423)
        self.assertEqual(req(self.admin, "post", f"/users/{uid}/unlock").status_code, 200)
        login("verrou1", STRONG)

    def test_unknown_user_gets_same_error(self):
        a = req(APP.test_client(), "post", "/auth/login", {"username": "inconnu", "password": "x"})
        b = req(APP.test_client(), "post", "/auth/login", {"username": "meca1", "password": "x"})
        self.assertEqual((a.status_code, a.get_json()["error"]), (b.status_code, b.get_json()["error"]))

    def test_temporary_password_flow_and_session_invalidation(self):
        r = req(self.admin, "post", "/users", {"username": "nouveau1", "full_name": "Nouveau", "role": "mechanic"})
        temp = r.get_json()["temporary_password"]
        a, b = login("nouveau1", temp), login("nouveau1", temp)
        self.assertTrue(req(a, "get", "/auth/me").get_json()["must_change_password"])
        blocked = req(a, "get", "/vehicles")
        self.assertEqual((blocked.status_code, blocked.get_json()["code"]), (403, "password_change_required"))
        self.assertEqual(req(b, "post", "/auth/change-password",
                             {"current_password": temp, "new_password": "court"}).status_code, 400)
        self.assertEqual(req(b, "post", "/auth/change-password",
                             {"current_password": temp, "new_password": "nouveau1-Passw0rd!"}).status_code, 400)
        ok = req(b, "post", "/auth/change-password", {"current_password": temp, "new_password": "N0uveau!MotDePasse9"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(req(b, "get", "/vehicles").status_code, 200)
        self.assertEqual(req(a, "get", "/auth/me").status_code, 401)  # l'autre session est coupée

    def test_login_me_change_password_flow(self):
        # Flux complet : login avec mot de passe temporaire -> /auth/me confirme
        # le drapeau -> changement de mot de passe -> /auth/me confirme qu'il
        # est vidé et que la session reste valide (pas de boucle vers le login).
        r = req(self.admin, "post", "/users", {"username": "flux1", "full_name": "Flux", "role": "mechanic"})
        temp = r.get_json()["temporary_password"]
        c = login("flux1", temp)
        self.assertTrue(req(c, "get", "/auth/me").get_json()["must_change_password"])
        ok = req(c, "post", "/auth/change-password",
                 {"current_password": temp, "new_password": "Flux!MotDePasse1"})
        self.assertEqual(ok.status_code, 200, ok.get_json())
        me = req(c, "get", "/auth/me").get_json()
        self.assertFalse(me["must_change_password"])
        self.assertEqual(req(c, "get", "/vehicles").status_code, 200)

    def test_auth_endpoints_require_session_cookie(self):
        # Sans cookie de session (navigateur qui ne l'a pas enregistré, par
        # exemple en HTTP direct alors que le cookie est marqué Secure),
        # /auth/me et /auth/change-password répondent 401 : c'est ce 401 que
        # le JavaScript doit désormais expliquer au lieu de boucler.
        c = APP.test_client()
        r = req(c, "get", "/auth/me")
        self.assertEqual((r.status_code, r.get_json()["code"]), (401, "auth_required"))
        r = req(c, "post", "/auth/change-password",
                {"current_password": "x", "new_password": "N0uveau!MotDePasse9"})
        self.assertEqual((r.status_code, r.get_json()["code"]), (401, "auth_required"))

    def test_session_idle_timeout(self):
        c = login("meca2")
        self.assertEqual(req(c, "get", "/vehicles").status_code, 200)
        with c.session_transaction() as s:
            s["last"] = int(time.time()) - 31 * 60
        self.assertEqual(req(c, "get", "/vehicles").status_code, 401)

    def test_deactivation_cuts_access(self):
        uid = self.make_user("temporaire1", "mechanic")
        c = login("temporaire1", STRONG)
        self.assertEqual(req(c, "get", "/vehicles").status_code, 200)
        self.assertEqual(req(self.admin, "put", f"/users/{uid}", {"active": False}).status_code, 200)
        self.assertEqual(req(c, "get", "/vehicles").status_code, 401)

    def test_totp_enrollment_login_and_replay(self):
        self.make_user("deuxfa1", "manager", depot_id=self.depots["Montréal"])
        c = login("deuxfa1", STRONG)
        setup = req(c, "post", "/auth/totp/setup").get_json()
        secret = setup["secret"]
        self.assertTrue(setup["qr"].startswith("data:image/svg+xml"))  # code QR à scanner
        self.assertIn("otpauth://totp/", setup["uri"])
        self.assertEqual(req(c, "post", "/auth/totp/enable", {"code": "000000"}).status_code, 400)
        code = sec.totp_code(secret)
        self.assertEqual(req(c, "post", "/auth/totp/enable", {"code": code}).status_code, 200)
        c2 = APP.test_client()
        r = req(c2, "post", "/auth/login", {"username": "deuxfa1", "password": STRONG})
        self.assertEqual(r.get_json()["code"], "otp_required")
        r = req(c2, "post", "/auth/login", {"username": "deuxfa1", "password": STRONG, "otp": code})
        self.assertEqual(r.status_code, 401)  # même code : rejeu refusé
        nxt = sec.totp_code(secret, at=time.time() + 30)
        r = req(c2, "post", "/auth/login", {"username": "deuxfa1", "password": STRONG, "otp": nxt})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["totp_enabled"])

    def test_totp_qr_code(self):
        with APP.test_request_context("/"):
            uri = sec.totp_qr_data_uri("JBSWY3DPEHPK3PXP", "testeur")
        self.assertTrue(uri.startswith("data:image/svg+xml"))
        svg = urllib.parse.unquote(uri.split(",", 1)[1])
        self.assertIn("<svg", svg)
        self.assertGreater(len(svg), 500)

    def test_password_policy(self):
        for bad in ("court", "toutenminuscule1234", "Contient-verrou-Aa1!"):
            r = req(self.admin, "post", "/users", {"username": "verrou", "full_name": "V", "role": "driver",
                                                   "password": bad})
            self.assertEqual(r.status_code, 400, bad)


class TestAdmin(Base):
    def test_user_admin_rules(self):
        self.assertEqual(req(self.mgr, "post", "/users", {}).status_code, 403)
        me = req(self.admin, "get", "/auth/me").get_json()["id"]
        self.assertEqual(req(self.admin, "put", f"/users/{me}", {"active": False}).status_code, 409)
        self.assertEqual(req(self.admin, "put", f"/users/{me}", {"role": "manager"}).status_code, 409)
        self.make_role("rh_adjoint", ["user.manage", "vehicle.view"])
        self.make_user("rh1", "rh_adjoint")
        rh = login("rh1", STRONG)
        self.assertEqual(req(rh, "get", "/users").status_code, 200)
        self.assertEqual(req(rh, "post", "/users", {"username": "pirate", "full_name": "P", "role": "admin",
                                                    "password": STRONG}).status_code, 403)
        self.assertEqual(req(rh, "put", f"/users/{me}", {"full_name": "Pirate"}).status_code, 403)
        self.assertEqual(req(rh, "post", f"/users/{me}/reset-password").status_code, 403)

    def make_role(self, code, perms):
        r = req(self.admin, "post", "/roles", {"code": code, "label": code.title(), "permissions": perms})
        self.assertIn(r.status_code, (201, 409), r.get_json())

    def test_custom_role_permissions_apply_immediately(self):
        self.make_role("inspecteur", ["vehicle.view", "repair.view"])
        self.make_user("insp1", "inspecteur")
        c = login("insp1", STRONG)
        self.assertEqual(req(c, "get", "/vehicles").status_code, 200)
        self.assertEqual(req(c, "post", "/repairs", {"vehicle_id": self.mtl_vehicle, "title": "x"}).status_code, 403)
        r = req(self.admin, "put", "/roles/inspecteur", {"permissions": ["vehicle.view", "repair.view", "repair.create"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(req(c, "post", "/repairs", {"vehicle_id": self.mtl_vehicle, "title": "x"}).status_code, 201)

    def test_role_management_guards(self):
        self.make_role("ops", ["role.manage", "vehicle.view", "repair.view"])
        self.make_role("cible", ["vehicle.view"])
        self.make_user("ops1", "ops")
        c = login("ops1", STRONG)
        r = req(c, "put", "/roles/cible", {"permissions": ["vehicle.view", "user.manage"]})
        self.assertEqual(r.status_code, 403)  # ne peut accorder ce qu'il ne possède pas
        self.assertEqual(req(c, "put", "/roles/cible", {"permissions": ["vehicle.view", "repair.view"]}).status_code, 200)
        self.assertEqual(req(c, "put", "/roles/ops", {"permissions": ["role.manage"]}).status_code, 403)
        self.assertEqual(req(self.admin, "put", "/roles/admin", {"permissions": []}).status_code, 409)
        self.assertEqual(req(self.admin, "delete", "/roles/manager").status_code, 409)
        self.assertEqual(req(self.admin, "delete", "/roles/ops").status_code, 409)  # encore utilisé
        self.assertEqual(req(self.admin, "put", "/roles/cible", {"permissions": ["n.importe.quoi"]}).status_code, 400)
        self.assertEqual(req(self.admin, "delete", "/roles/cible").status_code, 200)

    def test_audit_filters(self):
        r = req(self.admin, "get", "/audit?action=auth.&per_page=5").get_json()
        self.assertTrue(r["items"])
        self.assertTrue(all(i["action"].startswith("auth.") for i in r["items"]))
        self.assertEqual(req(self.admin, "get", "/audit?from=pas-une-date").status_code, 400)


class TestVehicles(Base):
    def test_pagination_search_and_filters(self):
        r = req(self.admin, "get", "/vehicles?per_page=50").get_json()
        total = r["total"]
        self.assertGreaterEqual(total, 120)
        self.assertEqual((len(r["items"]), r["pages"]), (50, -(-total // 50)))
        self.assertEqual(req(self.admin, "get", "/vehicles?per_page=99999").get_json()["per_page"], 200)
        last = req(self.admin, "get", f"/vehicles?page={r['pages']}&per_page=50").get_json()["items"]
        self.assertEqual(len(last), total - 50 * (r["pages"] - 1))
        for q in ("%", "_", "' OR 1=1 --", '"; DROP TABLE vehicles; --'):
            self.assertEqual(req(self.admin, "get", "/vehicles", None, query_string={"q": q}).get_json()["total"], 0, q)
        trucks = req(self.admin, "get", "/vehicles?kind=truck&per_page=200").get_json()["items"]
        self.assertTrue(trucks and all(t["kind"] == "truck" for t in trucks))
        self.assertEqual(req(self.admin, "get", "/vehicles?kind=bateau").status_code, 400)
        self.assertEqual(req(self.admin, "get", "/vehicles?sort=nimporte&dir=desc").status_code, 200)
        unit = trucks[0]["unit"]
        self.assertEqual(req(self.admin, "get", "/vehicles", None, query_string={"q": unit.lower()}).get_json()["total"], 1)

    def test_create_update_and_odometer_permission(self):
        r = req(self.mgr, "post", "/vehicles", {"unit": "t-9001", "make": "Volvo", "kind": "truck"})
        self.assertEqual(r.status_code, 201)
        vid = r.get_json()["id"]
        self.assertEqual(req(self.mgr, "post", "/vehicles", {"unit": "T-9001"}).status_code, 409)  # sans égard à la casse
        self.assertEqual(req(self.mgr, "post", "/vehicles", {"unit": "T-9002", "kind": "bateau"}).status_code, 400)
        self.assertEqual(req(self.mgr, "post", "/vehicles", {"unit": "T-9002", "odometer_km": -5}).status_code, 400)
        self.assertEqual(req(self.admin, "post", "/roles", {"code": "editeur", "label": "Éditeur", "permissions":
                                                            ["vehicle.view", "vehicle.edit"]}).status_code, 201)
        self.make_user("edit1", "editeur")
        c = login("edit1", STRONG)
        self.assertEqual(req(c, "put", f"/vehicles/{self.mtl_vehicle}", {"notes": "ok"}).status_code, 200)
        self.assertEqual(req(c, "put", f"/vehicles/{self.mtl_vehicle}", {"odometer_km": 5}).status_code, 403)
        self.assertEqual(req(self.admin, "put", f"/vehicles/{vid}", {"odometer_km": 1234}).status_code, 200)
        self.assertEqual(req(self.admin, "get", f"/vehicles/{vid}").get_json()["odometer_km"], 1234)
        diff = [a for a in req(self.admin, "get", f"/audit?entity=vehicle&entity_id={vid}").get_json()["items"]
                if a["action"] == "vehicle.update"][0]["detail"]
        self.assertEqual(diff["odometer_km"], [0, 1234])


class TestMaintenance(Base):
    def test_plan_lifecycle(self):
        vid = self.mtl_vehicle
        r = req(self.mgr, "post", f"/vehicles/{vid}/plans", {"task": "Test huile", "interval_km": 10000, "interval_days": 90})
        self.assertEqual(r.status_code, 201)
        pid = r.get_json()["id"]
        plan = [p for p in req(self.mgr, "get", f"/vehicles/{vid}/plans").get_json()["items"] if p["id"] == pid][0]
        self.assertEqual(plan["state"], "ok")
        odo = req(self.mgr, "get", f"/vehicles/{vid}").get_json()["odometer_km"]
        req(self.mgr, "put", f"/plans/{pid}", {"last_done_km": max(0, odo - 20000), "last_done_date": "2020-01-01"})
        plan = [p for p in req(self.mgr, "get", f"/vehicles/{vid}/plans").get_json()["items"] if p["id"] == pid][0]
        self.assertEqual(plan["state"], "overdue")
        due = req(self.mgr, "get", "/maintenance/due").get_json()
        self.assertGreaterEqual(due["overdue_total"], 1)
        self.assertEqual(due["items"][0]["state"], "overdue")
        # une intervention d'entretien terminée liée au plan le remet à zéro
        self.new_repair(self.meca1, vid, plan_id=pid, status="done", odometer_km=odo)
        plan = [p for p in req(self.mgr, "get", f"/vehicles/{vid}/plans").get_json()["items"] if p["id"] == pid][0]
        self.assertEqual(plan["state"], "ok")
        self.assertEqual(plan["last_done_km"], odo)
        # plan invalide pour un autre véhicule
        r = req(self.meca1, "post", "/repairs", {"vehicle_id": self.qc_vehicle, "title": "x", "plan_id": pid})
        self.assertEqual(r.status_code, 404)
        # un mécanicien consulte mais ne gère pas les plans
        self.assertEqual(req(self.meca1, "post", f"/vehicles/{vid}/plans", {"task": "x", "interval_km": 5}).status_code, 403)
        self.assertEqual(req(self.meca1, "get", f"/vehicles/{vid}/plans").status_code, 200)


class TestAttachments(Base):
    def test_photo_processing_and_access(self):
        rid = self.new_repair(self.meca1, self.mtl_vehicle)
        r = upload(self.meca1, rid, jpeg((4000, 3000), exif=True))
        self.assertEqual(r.status_code, 201, r.get_json())
        aid = r.get_json()["id"]
        f = req(self.meca1, "get", f"/attachments/{aid}/file")
        img = Image.open(io.BytesIO(f.data))
        self.assertEqual(f.mimetype, "image/jpeg")
        self.assertLessEqual(max(img.size), 2560)  # réduit
        self.assertEqual(len(img.getexif()), 0)  # métadonnées retirées
        t = req(self.meca1, "get", f"/attachments/{aid}/thumb")
        self.assertLessEqual(max(Image.open(io.BytesIO(t.data)).size), 360)
        self.assertEqual(req(self.qc, "get", f"/attachments/{aid}/file").status_code, 404)  # autre dépôt
        self.assertEqual(req(APP.test_client(), "get", f"/attachments/{aid}/file").status_code, 401)
        self.assertEqual(req(self.meca2, "delete", f"/attachments/{aid}").status_code, 403)
        self.assertEqual(req(self.meca1, "delete", f"/attachments/{aid}").status_code, 200)

    def test_rejects_bad_files(self):
        rid = self.new_repair(self.meca1, self.mtl_vehicle)
        self.assertEqual(upload(self.meca1, rid, b"ceci n'est pas une image", "x.jpg").status_code, 415)
        self.assertEqual(upload(self.meca1, rid, b"<html><script>alert(1)</script></html>", "x.html").status_code, 415)
        self.assertEqual(upload(self.meca1, rid, os.urandom(1_500_000)).status_code, 413)
        self.assertEqual(upload(self.meca1, rid, os.urandom(3_000_000)).status_code, 413)
        self.assertEqual(upload(self.meca1, rid, b"").status_code, 400)
        pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
        self.assertEqual(upload(self.meca1, rid, pdf, "facture.pdf").status_code, 403)  # le mécanicien : photos seulement
        r = upload(self.mgr, rid, pdf, "../../etc/facture.pdf")
        self.assertEqual(r.status_code, 201)
        got = req(self.mgr, "get", f"/attachments/{r.get_json()['id']}/file")
        self.assertEqual(got.mimetype, "application/pdf")
        self.assertIn("attachment", got.headers["Content-Disposition"])
        self.assertEqual(sql("SELECT original_name FROM attachments WHERE id = ?", (r.get_json()["id"],))[0][0],
                         "facture.pdf")

    def test_validated_repair_locks_uploads(self):
        rid = self.new_repair(self.meca1, self.mtl_vehicle, status="done")
        req(self.mgr, "post", f"/repairs/{rid}/validate")
        self.assertEqual(upload(self.meca1, rid, jpeg()).status_code, 403)

    @unittest.skipUnless(HAVE_HEIF, "pillow-heif non installé")
    def test_heic_upload_accepted(self):
        # Cas exact de Gino : photo iPhone HEIC, avec EXIF Apple
        rid = self.new_repair(self.meca1, self.mtl_vehicle)
        r = upload(self.meca1, rid, heic((4000, 3000), exif=True), "IMG_2696.heic")
        self.assertEqual(r.status_code, 201, r.get_json())
        aid = r.get_json()["id"]
        f = req(self.meca1, "get", f"/attachments/{aid}/file")
        self.assertEqual(f.mimetype, "image/jpeg")
        self.assertTrue(f.data[:3] == b"\xff\xd8\xff")  # servi en JPEG
        self.assertNotIn(b"Exif", f.data)  # métadonnées retirées (dont GPS)
        img = Image.open(io.BytesIO(f.data))
        self.assertLessEqual(max(img.size), 2560)
        self.assertEqual(len(img.getexif()), 0)
        t = req(self.meca1, "get", f"/attachments/{aid}/thumb")
        self.assertEqual(t.status_code, 200)
        self.assertLessEqual(max(Image.open(io.BytesIO(t.data)).size), 360)
        # Même photo avec une extension .jpeg (nom affiché par l'iPhone de Gino)
        r = upload(self.meca1, rid, heic((800, 600)), "IMG_2696.jpeg")
        self.assertEqual(r.status_code, 201, r.get_json())
        # AVIF (décodé par pillow-heif) accepté aussi
        r = upload(self.meca1, rid, avif(), "photo.avif")
        self.assertEqual(r.status_code, 201, r.get_json())
        # Un fichier non image est toujours rejeté, avec le message à jour
        r = upload(self.meca1, rid, b"ceci n'est pas une image", "x.jpg")
        self.assertEqual(r.status_code, 415)
        self.assertIn("HEIC", r.get_json()["error"])


class TestReports(Base):
    def test_cost_report_matches_export(self):
        rep = req(self.admin, "get", "/reports/costs?per_page=200").get_json()
        resp = req(self.admin, "get", "/reports/export/repairs.csv")
        self.assertTrue(resp.data.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.DictReader(io.StringIO(resp.data.decode("utf-8-sig")), delimiter=";"))
        total = sum(float(r["total"].replace(",", ".")) for r in rows)
        self.assertAlmostEqual(total, rep["totals"]["total"], places=2)
        self.assertEqual(len(rows), rep["totals"]["repair_count"])
        self.assertAlmostEqual(sum(w["total"] for w in rep["by_worker"]), rep["totals"]["total"], places=2)
        self.assertAlmostEqual(sum(m["total"] for m in rep["by_month"]), rep["totals"]["total"], places=2)
        mtl = req(self.mgr, "get", "/reports/costs").get_json()["totals"]["total"]
        self.assertLess(mtl, rep["totals"]["total"])  # le gérant ne voit que son dépôt
        self.assertEqual(req(self.meca1, "get", "/reports/export/repairs.csv").status_code, 403)
        self.assertEqual(req(self.admin, "get", "/reports/costs?from=2999-01-01").get_json()["totals"]["total"], 0)

    def test_csv_formula_injection_neutralised(self):
        self.new_repair(self.mgr, self.mtl_vehicle, title='=HYPERLINK("http://pirate.example","clic")')
        text = req(self.mgr, "get", "/reports/export/repairs.csv").data.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", text)
        self.assertNotIn(";=HYPERLINK", text)

    def test_summary(self):
        s = req(self.admin, "get", "/reports/summary").get_json()
        self.assertEqual(s["vehicles"]["total"], req(self.admin, "get", "/vehicles?per_page=1").get_json()["total"])
        self.assertIn("overdue", s["maintenance"])


class TestGeotab(Base):
    def test_disabled_then_simulation_respects_scope(self):
        r = req(self.mgr, "post", "/geotab/sync")
        self.assertEqual((r.status_code, r.get_json()["code"]), (409, "geotab_disabled"))
        before = req(self.admin, "get", f"/vehicles/{self.qc_vehicle}").get_json()
        os.environ["GEOTAB_MODE"] = "simulation"
        try:
            r = req(self.mgr, "post", "/geotab/sync")
            self.assertEqual(r.status_code, 200)
            expected = len([v for v in req(self.mgr, "get", "/vehicles?per_page=200").get_json()["items"]
                            if v["status"] != "retired"])
            self.assertEqual(r.get_json()["updated"], expected)
            after = req(self.admin, "get", f"/vehicles/{self.qc_vehicle}").get_json()
            self.assertEqual((before["last_lat"], before["last_seen"]), (after["last_lat"], after["last_seen"]))
            self.assertEqual(req(self.meca1, "post", "/geotab/sync").status_code, 403)
            self.assertEqual(req(self.mgr, "get", "/geotab/status").get_json()["mode"], "simulation")
            self.assertEqual(req(self.meca1, "get", "/geotab/status").status_code, 403)  # pas de carte pour le mécano
        finally:
            os.environ.pop("GEOTAB_MODE", None)

    def test_map_scope(self):
        pts = req(self.mgr, "get", "/vehicles/map").get_json()["items"]
        ids = {v["id"] for v in req(self.mgr, "get", "/vehicles?per_page=200").get_json()["items"]}
        self.assertTrue(pts and all(p["id"] in ids for p in pts))
        self.assertEqual(req(self.drv, "get", "/vehicles/map").status_code, 403)


class TestImport(Base):
    def up(self, client, path, text, dry=False, enc="utf-8"):
        data = {"file": (io.BytesIO(text.encode(enc)), "x.csv")}
        if dry:
            data["dry_run"] = "1"
        return client.post("/api/v1" + path, data=data, headers=H, content_type="multipart/form-data")

    def count(self):
        return req(self.admin, "get", "/vehicles?per_page=1").get_json()["total"]

    def test_vehicles_import_french_excel(self):
        before = self.count()
        txt = ("Unité;Type;Marque;Modèle;Année;Plaque;NIV;Dépôt;Statut;Kilométrage\n"
               "IMP-001;Camion;Volvo;VNL;2020;X1;;Sherbrooke;Actif;245 000,5\n"
               "IMP-002;Remorque;Manac;Fourgon;2018;;;Montréal;En service;0\n")
        r = self.up(self.admin, "/vehicles/import", txt, dry=True, enc="cp1252")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["vehicles"], 2)
        self.assertEqual(self.count(), before)            # l'aperçu n'enregistre rien
        self.assertNotIn("Sherbrooke", [d["name"] for d in req(self.admin, "get", "/depots").get_json()["items"]])
        r = self.up(self.admin, "/vehicles/import", txt, enc="cp1252")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["depots_created"], ["Sherbrooke"])
        self.assertEqual(self.count(), before + 2)
        v = req(self.admin, "get", "/vehicles?q=IMP-001").get_json()["items"][0]
        self.assertEqual((v["kind"], v["status"], v["odometer_km"]), ("truck", "active", 245000.5))
        self.assertEqual(self.up(self.admin, "/vehicles/import", txt, enc="cp1252").status_code, 422)  # doublons
        self.assertEqual(self.count(), before + 2)

    def test_vehicles_import_all_or_nothing(self):
        before = self.count()
        txt = "unit,kind,year\nOK-1,truck,2020\nOK-2,truck,3000\nOK-3,spaceship,2020\nOK-1,truck,2020\n"
        r = self.up(self.admin, "/vehicles/import", txt)
        j = r.get_json()
        self.assertEqual(r.status_code, 422)
        self.assertEqual(sorted(e["line"] for e in j["errors"]), [3, 4, 5])
        self.assertEqual(self.count(), before)

    def test_vehicles_import_permissions_and_scope(self):
        self.assertEqual(self.up(self.meca1, "/vehicles/import", "unit\nZ-1\n").status_code, 403)
        self.assertEqual(self.up(self.drv, "/vehicles/import", "unit\nZ-1\n").status_code, 403)
        r = self.up(self.mgr, "/vehicles/import", "unit,depot\nMGR-1,Québec\n")   # gérant de Montréal
        self.assertEqual(r.status_code, 422)
        r = self.up(self.mgr, "/vehicles/import", "unit\nMGR-2\n")
        self.assertEqual(r.status_code, 200, r.get_json())
        v = req(self.mgr, "get", "/vehicles?q=MGR-2").get_json()["items"]
        self.assertEqual(len(v), 1)       # rattaché de force à son dépôt, donc visible

    def test_users_import(self):
        txt = ("Nom complet;Rôle;Dépôt;Courriel\nÉric Lévesque;Mécanicien;Montréal;eric@ex.com\n"
               "Éric Lévesque;Chauffeur;Montréal;\nAnne Roy;Gérant;Québec;\n")
        r = self.up(self.admin, "/users/import", txt, dry=True)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["accounts"], [])
        r = self.up(self.admin, "/users/import", txt)
        j = r.get_json()
        self.assertEqual(r.status_code, 200, j)
        names = [a["username"] for a in j["accounts"]]
        self.assertEqual(names, ["eric.levesque", "eric.levesque2", "anne.roy"])
        c = APP.test_client()
        r = req(c, "post", "/auth/login", {"username": "anne.roy", "password": j["accounts"][2]["temporary_password"]})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["must_change_password"])
        self.assertEqual(self.up(self.mgr, "/users/import", txt).status_code, 403)
        bad = self.up(self.admin, "/users/import", "full_name,role\nZed,pirate\n")
        self.assertEqual(bad.status_code, 422)

    def test_template_and_garbage(self):
        r = req(self.admin, "get", "/import/template/vehicles")
        self.assertEqual(r.status_code, 200)
        self.assertIn("unit;kind", r.get_data(as_text=True))
        self.assertEqual(self.up(self.admin, "/vehicles/import", "foo,bar\n1,2\n").status_code, 400)
        self.assertEqual(self.up(self.admin, "/vehicles/import", "").status_code, 400)
        self.assertEqual(req(self.admin, "post", "/vehicles/import", {}).status_code, 400)


class TestProxyHeaders(unittest.TestCase):
    """En-têtes derrière Cloudflare Tunnel : un seul saut de confiance (ProxyFix, x_for=1)."""

    def _probe_app(self, app):
        # Route de diagnostic, propre à l'instance de test : elle expose
        # l'adresse et le schéma vus par l'application, après ProxyFix.
        # À enregistrer avant la première requête de l'instance.
        @app.get("/_test_proxy")
        def _test_proxy():
            return {"remote_addr": request.remote_addr, "scheme": request.scheme}
        return app.test_client()

    def test_tunnel_headers(self):
        app2 = create_app({"PROXY_HOPS": 1})
        c2 = self._probe_app(app2)
        r = c2.get("/_test_proxy", headers={
            "X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"}).get_json()
        self.assertEqual((r["remote_addr"], r["scheme"]), ("203.0.113.7", "https"))
        # CF-Connecting-IP seul n'est pas une source de confiance : il est ignoré.
        r = c2.get("/_test_proxy", headers={"CF-Connecting-IP": "203.0.113.7"}).get_json()
        self.assertEqual(r["remote_addr"], "127.0.0.1")
        # Avec deux valeurs, c'est la dernière (le tunnel) qui compte.
        r = c2.get("/_test_proxy", headers={
            "X-Forwarded-For": "203.0.113.7, 10.0.0.5", "X-Forwarded-Proto": "https"}).get_json()
        self.assertEqual(r["remote_addr"], "10.0.0.5")
        # Sans proxy configuré, les en-têtes transmis sont ignorés.
        app0 = create_app({"PROXY_HOPS": 0})
        c0 = self._probe_app(app0)
        r = c0.get("/_test_proxy", headers={
            "X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"}).get_json()
        self.assertEqual((r["remote_addr"], r["scheme"]), ("127.0.0.1", "http"))


class TestRateLimitDB(unittest.TestCase):
    """Le compteur anti-force-brute est en base : il tient entre processus et redémarrages."""

    def test_limit_persists_in_database_across_instances(self):
        key = "test:limite"
        sql("DELETE FROM ip_rate_limits WHERE key = ?", (key,))
        with APP.test_request_context("/"):
            sec.ip_limit(key, 2, 60)
            sec.ip_limit(key, 2, 60)
            with self.assertRaises(ApiError) as cm:
                sec.ip_limit(key, 2, 60)
            self.assertEqual(cm.exception.status, 429)
        rows = sql("SELECT COUNT(*) FROM ip_rate_limits WHERE key = ?", (key,))
        self.assertEqual(rows[0][0], 2)
        # Une deuxième instance de l'application (autre processus gunicorn)
        # voit le même compteur : la limite tient toujours.
        app2 = create_app()
        with app2.test_request_context("/"):
            with self.assertRaises(ApiError):
                sec.ip_limit(key, 2, 60)
        sql("DELETE FROM ip_rate_limits WHERE key = ?", (key,))

    def test_limit_expires(self):
        key = "test:expire"
        sql("DELETE FROM ip_rate_limits WHERE key = ?", (key,))
        with APP.test_request_context("/"):
            sec.ip_limit(key, 1, 0.05)  # fenêtre de 50 ms
            with self.assertRaises(ApiError):
                sec.ip_limit(key, 1, 0.05)
        time.sleep(0.1)
        with APP.test_request_context("/"):
            sec.ip_limit(key, 1, 0.05)  # expiré : accepté de nouveau
        sql("DELETE FROM ip_rate_limits WHERE key = ?", (key,))


class TestGeotabLive(Base):
    """Le mode réel Geotab est expérimental : confirmation explicite exigée."""

    def _set_live_env(self):
        os.environ.update(GEOTAB_DATABASE="db-test", GEOTAB_USER="u", GEOTAB_PASSWORD="p")
        os.environ.pop("GEOTAB_LIVE_CONFIRMED", None)
        os.environ.pop("GEOTAB_MODE", None)

    def _clear_live_env(self):
        for k in ("GEOTAB_DATABASE", "GEOTAB_USER", "GEOTAB_PASSWORD", "GEOTAB_LIVE_CONFIRMED"):
            os.environ.pop(k, None)

    def test_live_requires_confirmation(self):
        self._set_live_env()
        try:
            st = req(self.mgr, "get", "/geotab/status").get_json()
            self.assertEqual(st["mode"], "live")
            self.assertTrue(st["live_experimental"])
            self.assertFalse(st["live_confirmed"])
            r = req(self.mgr, "post", "/geotab/sync", {})
            self.assertEqual((r.status_code, r.get_json()["code"]), (409, "geotab_live_unconfirmed"))
        finally:
            self._clear_live_env()

    def test_live_confirmed_by_env_or_checkbox(self):
        self._set_live_env()
        try:
            with mock.patch("fleet.geotab.fetch_snapshots", return_value={}) as f:
                r = req(self.mgr, "post", "/geotab/sync", {"confirm_live": True})
                self.assertEqual(r.status_code, 200, r.get_json())
                self.assertTrue(f.called)
            os.environ["GEOTAB_LIVE_CONFIRMED"] = "1"
            with mock.patch("fleet.geotab.fetch_snapshots", return_value={}) as f:
                r = req(self.mgr, "post", "/geotab/sync", {})
                self.assertEqual(r.status_code, 200, r.get_json())
                self.assertTrue(f.called)
            st = req(self.mgr, "get", "/geotab/status").get_json()
            self.assertTrue(st["live_confirmed"])
        finally:
            self._clear_live_env()


class TestLeafletLocal(Base):
    """La carte est servie localement : plus aucune dépendance à unpkg.com."""

    def test_leaflet_served_locally(self):
        r = APP.test_client().get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"/static/vendor/leaflet/leaflet.js", r.data)
        self.assertIn(b"/static/vendor/leaflet/leaflet.css", r.data)
        self.assertNotIn(b"unpkg.com", r.data)
        js = APP.test_client().get("/static/vendor/leaflet/leaflet.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn(b"1.9.4", js.data)
        css = APP.test_client().get("/static/vendor/leaflet/leaflet.css")
        self.assertEqual(css.status_code, 200)
        self.assertNotIn("unpkg.com", r.headers["Content-Security-Policy"])


class TestVehiclePhoto(Base):
    def _upload(self, client, vid, data, name="photo.jpg"):
        return client.post(f"/api/v1/vehicles/{vid}/photo", headers=H,
                           data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")

    def test_upload_replace_delete(self):
        r = req(self.mgr, "post", "/vehicles",
                {"unit": "t-photo1", "kind": "truck", "depot_id": self.depots["Montréal"]})
        self.assertEqual(r.status_code, 201, r.get_json())
        vid = r.get_json()["id"]
        r = self._upload(self.mgr, vid, jpeg((4000, 3000), exif=True))
        self.assertEqual(r.status_code, 200, r.get_json())
        detail = req(self.mgr, "get", f"/vehicles/{vid}").get_json()
        self.assertIn("photo_thumb_url", detail)
        pic = req(self.mgr, "get", f"/vehicles/{vid}/photo")
        img = Image.open(io.BytesIO(pic.data))
        self.assertEqual(pic.mimetype, "image/jpeg")
        self.assertLessEqual(max(img.size), 2560)
        self.assertEqual(len(img.getexif()), 0)  # métadonnées retirées
        t = req(self.mgr, "get", f"/vehicles/{vid}/photo/thumb")
        self.assertLessEqual(max(Image.open(io.BytesIO(t.data)).size), 360)
        # remplacement : la nouvelle photo est servie
        self.assertEqual(self._upload(self.mgr, vid, jpeg((100, 80))).status_code, 200)
        # un mécanicien (sans vehicle.edit) ne peut pas téléverser
        self.assertEqual(self._upload(self.meca1, vid, jpeg()).status_code, 403)
        # un fichier non image est refusé
        self.assertEqual(self._upload(self.mgr, vid, b"pas une image", "notes.txt").status_code, 415)
        # suppression
        self.assertEqual(req(self.mgr, "delete", f"/vehicles/{vid}/photo").status_code, 200)
        self.assertNotIn("photo_thumb_url", req(self.mgr, "get", f"/vehicles/{vid}").get_json())
        self.assertEqual(req(self.mgr, "get", f"/vehicles/{vid}/photo").status_code, 404)
        self.assertEqual(req(self.mgr, "delete", f"/vehicles/{vid}/photo").status_code, 404)

    @unittest.skipUnless(HAVE_HEIF, "pillow-heif non installé")
    def test_vehicle_photo_heic(self):
        r = req(self.mgr, "post", "/vehicles",
                {"unit": "t-photo-heic", "kind": "truck", "depot_id": self.depots["Montréal"]})
        vid = r.get_json()["id"]
        r = self._upload(self.mgr, vid, heic((4000, 3000), exif=True), "IMG_2697.heic")
        self.assertEqual(r.status_code, 200, r.get_json())
        pic = req(self.mgr, "get", f"/vehicles/{vid}/photo")
        self.assertEqual(pic.mimetype, "image/jpeg")
        self.assertTrue(pic.data[:3] == b"\xff\xd8\xff")
        self.assertNotIn(b"Exif", pic.data)
        self.assertEqual(len(Image.open(io.BytesIO(pic.data)).getexif()), 0)

    def test_photo_visible_in_list(self):
        r = req(self.mgr, "post", "/vehicles",
                {"unit": "t-photo2", "kind": "car", "depot_id": self.depots["Montréal"]})
        vid = r.get_json()["id"]
        self._upload(self.mgr, vid, jpeg((200, 150)))
        items = req(self.mgr, "get", "/vehicles?q=t-photo2").get_json()["items"]
        self.assertEqual(len(items), 1)
        self.assertIn("photo_thumb_url", items[0])


class TestPep(Base):
    def _template(self, client, category):
        return req(client, "get", f"/pep/templates?category={category}").get_json()

    def test_templates_per_category(self):
        lourd = self._template(self.meca1, "lourd")
        sections = {s["section"]: s["items"] for s in lourd["sections"]}
        moteur = [k for k in sections if k.startswith("b. Moteur en marche")]
        self.assertEqual(len(moteur), 1)
        self.assertEqual(len(sections[moteur[0]]), 24)  # les 24 points du formulaire SAAQ
        self.assertEqual(sections[moteur[0]][0]["label"], "volant (jeu)")
        self.assertEqual(sections[moteur[0]][-1]["label"], "tous les reflecteurs")
        remorque = self._template(self.meca1, "remorque")
        labels = [s["section"] for s in remorque["sections"]]
        self.assertFalse(any("Moteur en marche" in s for s in labels))  # pas de moteur
        self.assertTrue(any("Eclairage" in s for s in labels))
        autre = self._template(self.meca1, "autre")
        self.assertTrue(any(s["section"].startswith("a. Moteur") for s in autre["sections"]))
        self.assertTrue(any("Production" in s["section"] for s in autre["sections"]))
        self.assertEqual(req(self.meca1, "get", "/pep/templates?category=bateau").status_code, 400)
        cats = req(self.meca1, "get", "/pep/templates").get_json()["categories"]
        self.assertEqual({c["code"] for c in cats}, {"lourd", "pickup", "auto", "remorque", "autre"})

    def test_create_save_load_and_result(self):
        tpl = self._template(self.meca1, "lourd")
        first_b = [s for s in tpl["sections"] if s["section"].startswith("b. Moteur")][0]["items"][0]
        # un point non conforme -> resultat "a_corriger"
        r = req(self.meca1, "post", f"/vehicles/{self.mtl_vehicle}/pep",
                {"category": "lourd", "inspection_date": "2026-12-15", "odometer_km": 123456,
                 "items": [{"template_id": first_b["id"], "status": "non_conforme",
                            "note": "Jeu excessif au volant"}]})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()["result"], "a_corriger")
        iid = r.get_json()["id"]
        detail = req(self.meca1, "get", f"/pep/{iid}").get_json()
        self.assertEqual(detail["result"], "a_corriger")
        self.assertEqual(detail["non_conforme_count"], 1)
        got = [it for s in detail["sections"] for it in s["items"] if it["template_id"] == first_b["id"]][0]
        self.assertEqual((got["status"], got["note"]), ("non_conforme", "Jeu excessif au volant"))
        # tous les points sont presents, les autres par defaut "conforme"
        self.assertEqual(sum(len(s["items"]) for s in detail["sections"]),
                         sum(len(s["items"]) for s in tpl["sections"]))
        # correction : tout conforme -> "conforme"
        ok = req(self.meca1, "put", f"/pep/{iid}",
                 {"items": [{"template_id": first_b["id"], "status": "conforme"}]})
        self.assertEqual((ok.status_code, ok.get_json()["result"]), (200, "conforme"))
        # creation sans items : conforme par defaut
        r = req(self.meca1, "post", f"/vehicles/{self.mtl_vehicle}/pep", {"category": "auto"})
        self.assertEqual((r.status_code, r.get_json()["result"]), (201, "conforme"))
        # listes : par vehicule et globale
        mine = req(self.meca1, "get", f"/vehicles/{self.mtl_vehicle}/pep").get_json()["items"]
        self.assertTrue(any(p["id"] == iid for p in mine))
        all_items = req(self.mgr, "get", "/pep?result=a_corriger").get_json()["items"]
        self.assertFalse(any(p["id"] == iid for p in all_items))
        # erreurs : categorie et point invalides, chauffeur refuse
        self.assertEqual(req(self.meca1, "post", f"/vehicles/{self.mtl_vehicle}/pep",
                             {"category": "bateau"}).status_code, 400)
        self.assertEqual(req(self.meca1, "post", f"/vehicles/{self.mtl_vehicle}/pep",
                             {"category": "lourd",
                              "items": [{"template_id": 999999, "status": "conforme"}]}).status_code, 400)
        self.assertEqual(req(self.drv, "post", f"/vehicles/{self.mtl_vehicle}/pep",
                             {"category": "lourd"}).status_code, 403)

    def test_pep_photo_upload(self):
        r = req(self.meca1, "post", f"/vehicles/{self.mtl_vehicle}/pep", {"category": "remorque"})
        iid = r.get_json()["id"]
        up = self.admin.post(f"/api/v1/pep/{iid}/attachments", headers=H,
                             data={"file": (io.BytesIO(jpeg((1200, 900), exif=True)), "freins.jpg")},
                             content_type="multipart/form-data")
        self.assertEqual(up.status_code, 201, up.get_json())
        detail = req(self.meca1, "get", f"/pep/{iid}").get_json()
        self.assertEqual(len(detail["attachments"]), 1)
        aid = detail["attachments"][0]["id"]
        f = req(self.meca1, "get", f"/attachments/{aid}/file")
        self.assertEqual(f.mimetype, "image/jpeg")
        self.assertEqual(len(Image.open(io.BytesIO(f.data)).getexif()), 0)

    @unittest.skipUnless(HAVE_HEIF, "pillow-heif non installé")
    def test_pep_photo_heic(self):
        r = req(self.meca1, "post", f"/vehicles/{self.mtl_vehicle}/pep", {"category": "remorque"})
        iid = r.get_json()["id"]
        up = self.admin.post(f"/api/v1/pep/{iid}/attachments", headers=H,
                             data={"file": (io.BytesIO(heic((1200, 900), exif=True)), "IMG_2696.heic")},
                             content_type="multipart/form-data")
        self.assertEqual(up.status_code, 201, up.get_json())
        detail = req(self.meca1, "get", f"/pep/{iid}").get_json()
        self.assertEqual(len(detail["attachments"]), 1)
        aid = detail["attachments"][0]["id"]
        f = req(self.meca1, "get", f"/attachments/{aid}/file")
        self.assertEqual(f.mimetype, "image/jpeg")
        self.assertTrue(f.data[:3] == b"\xff\xd8\xff")
        self.assertNotIn(b"Exif", f.data)


class TestTwoFAOptional(Base):
    def setUp(self):
        sql("DELETE FROM settings")
        super().setUp()

    def tearDown(self):
        sql("DELETE FROM settings")

    def _set_roles(self, roles):
        r = req(self.admin, "put", "/settings/security", {"require_2fa_roles": roles})
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_default_no_forced_enrollment(self):
        me = req(self.admin, "get", "/auth/me").get_json()
        self.assertFalse(me["must_enroll_2fa"])
        self.assertEqual(req(self.admin, "get", "/vehicles").status_code, 200)
        me = req(self.meca1, "get", "/auth/me").get_json()
        self.assertFalse(me["must_enroll_2fa"])

    def test_setting_a_role_forces_enrollment_for_that_role_only(self):
        # Un deuxième administrateur, pour ne pas bloquer l'admin de la classe
        # de test quand le rôle admin devient forcé.
        self.make_user("admin2fa", "admin")
        c2 = login("admin2fa", STRONG)
        self._set_roles(["admin"])
        c = login("admin", "Adm!nPass-2026x")
        self.assertTrue(req(c, "get", "/auth/me").get_json()["must_enroll_2fa"])
        blocked = req(c, "get", "/vehicles")
        self.assertEqual((blocked.status_code, blocked.get_json()["code"]),
                         (403, "2fa_enrollment_required"))
        self.assertTrue(req(c2, "get", "/auth/me").get_json()["must_enroll_2fa"])
        # le mécanicien n'est pas concerné
        m = login("meca1")
        self.assertFalse(req(m, "get", "/auth/me").get_json()["must_enroll_2fa"])
        self.assertEqual(req(m, "get", "/vehicles").status_code, 200)
        # l'admin forcé s'inscrit (chemin pending_ok), puis peut modifier le réglage
        secret = req(c2, "post", "/auth/totp/setup").get_json()["secret"]
        self.assertEqual(req(c2, "post", "/auth/totp/enable",
                             {"code": sec.totp_code(secret)}).status_code, 200)
        self.assertFalse(req(c2, "get", "/auth/me").get_json()["must_enroll_2fa"])
        r = req(c2, "put", "/settings/security", {"require_2fa_roles": ["mechanic"]})
        self.assertEqual(r.status_code, 200, r.get_json())
        # forcer le mécanicien seulement : l'admin ne l'est plus
        self.assertFalse(req(c, "get", "/auth/me").get_json()["must_enroll_2fa"])
        self.assertEqual(req(c, "get", "/vehicles").status_code, 200)
        self.assertTrue(req(m, "get", "/auth/me").get_json()["must_enroll_2fa"])
        self.assertEqual(req(m, "get", "/vehicles").status_code, 403)
        # réglage invalide / non administrateur
        self.assertEqual(req(self.admin, "put", "/settings/security",
                             {"require_2fa_roles": ["nimporte"]}).status_code, 400)
        self.assertEqual(req(self.mgr, "put", "/settings/security",
                             {"require_2fa_roles": []}).status_code, 403)
        self.assertEqual(req(self.mgr, "get", "/settings/security").status_code, 403)

    def test_voluntary_enrollment_still_works_and_admin_can_disable(self):
        uid = self.make_user("deuxfa8", "mechanic")
        c = login("deuxfa8", STRONG)
        self.assertFalse(req(c, "get", "/auth/me").get_json()["must_enroll_2fa"])
        secret = req(c, "post", "/auth/totp/setup").get_json()["secret"]
        code = sec.totp_code(secret)
        self.assertEqual(req(c, "post", "/auth/totp/enable", {"code": code}).status_code, 200)
        self.assertTrue(req(c, "get", "/auth/me").get_json()["totp_enabled"])
        # l'administrateur peut désactiver la 2FA du compte
        self.assertEqual(req(self.admin, "post", f"/users/{uid}/reset-2fa").status_code, 200)
        # la réinitialisation coupe les sessions : on se reconnecte (sans code, la 2FA est coupée)
        c = login("deuxfa8", STRONG)
        self.assertFalse(req(c, "get", "/auth/me").get_json()["totp_enabled"])
        # et un utilisateur dont le rôle est forcé ne peut pas la désactiver lui-même
        self._set_roles(["mechanic"])
        secret = req(c, "post", "/auth/totp/setup").get_json()["secret"]
        self.assertEqual(req(c, "post", "/auth/totp/enable",
                             {"code": sec.totp_code(secret)}).status_code, 200)
        self.assertEqual(req(c, "post", "/auth/totp/disable",
                             {"password": STRONG, "code": sec.totp_code(secret, at=time.time() + 30)}).status_code,
                         403)


if __name__ == "__main__":
    unittest.main()
