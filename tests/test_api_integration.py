"""Integration tests through the real Flask app (in-memory mode, no database)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import create_app


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(use_db=False, start_engine=False)
        cls.c = cls.app.test_client()
        cls.eng = cls.app.config["ENGINE"]

    def tick(self, n=1):
        for _ in range(n):
            self.eng.tick(1.0)

    def test_pages_render(self):
        for p in ("/", "/live", "/signals", "/emergency", "/analytics", "/settings"):
            self.assertEqual(self.c.get(p).status_code, 200, p)

    def test_state_and_apis(self):
        self.tick(5)
        s = self.c.get("/api/state").get_json()
        self.assertEqual(set(s["roads"]), {"North", "South", "East", "West"})
        self.assertIn("by_category", self.c.get("/api/vehicles").get_json())
        d = self.c.get("/api/density").get_json()
        self.assertIn(d["North"]["level"], ("LOW", "MEDIUM", "HIGH", "VERY HIGH"))
        self.assertIn("phase", self.c.get("/api/signals").get_json())

    def test_manual_control_and_validation(self):
        self.assertEqual(self.c.post("/api/signals/manual", json={"road": "Mars"}).status_code, 400)
        self.assertEqual(self.c.post("/api/signals/manual", json={"road": "south"}).status_code, 200)
        self.tick(8)
        sig = self.c.get("/api/signals").get_json()
        self.assertEqual((sig["active_road"], sig["mode"]), ("South", "manual"))
        self.assertEqual(self.c.post("/api/signals/auto", json={"mode": "auto"}).status_code, 200)

    def test_emergency_flow(self):
        self.assertEqual(self.c.post("/api/emergency/simulate", json={"road": "East"}).status_code, 200)
        self.tick(10)
        sig = self.c.get("/api/signals").get_json()
        self.assertEqual(sig["active_road"], "East")
        self.assertTrue(sig["emergency"]["active"])
        self.c.post("/api/emergency/clear")
        self.assertFalse(self.c.get("/api/signals").get_json()["emergency"]["active"])

    def test_ai_emergency_reports_unavailable(self):
        r = self.c.post("/api/emergency/analyze-video")
        self.assertEqual(r.status_code, 409)
        self.assertFalse(r.get_json()["ai_available"])

    def test_settings_validation(self):
        self.assertEqual(self.c.post("/api/settings", json={"min_green": 1}).status_code, 400)
        self.assertEqual(self.c.post("/api/settings", json={"min_green": 50, "max_green": 20}).status_code, 400)
        self.assertEqual(self.c.post("/api/settings", json={"th_low": 0.5, "th_medium": 0.4}).status_code, 400)
        r = self.c.post("/api/settings", json={"min_green": 12, "confidence": 0.4})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.eng.s["min_green"], 12)
        self.c.post("/api/settings", json={"min_green": 10})

    def test_video_source_and_fallback(self):
        r = self.c.post("/api/source/North", json={"type": "file", "path": "nope.mp4"})
        self.assertIn("not found", r.get_json()["source"]["error"])
        self.c.post("/api/source/North", json={"type": "simulation"})

    def test_sample_video_drives_real_pipeline(self):
        import time
        self.c.post("/api/source/West", json={"type": "file", "path": "sample_videos/west.mp4"})
        t0 = time.time()
        while time.time() - t0 < 10 and not self.eng._live_worker_cached("West"):
            time.sleep(0.2)
        self.assertTrue(self.eng._live_worker_cached("West"), "video worker did not come online")
        base = sum(self.eng.cumulative["West"].values())
        while time.time() - t0 < 25 and sum(self.eng.cumulative["West"].values()) - base < 3:
            self.tick(); time.sleep(0.5)
        st = self.c.get("/api/state").get_json()["roads"]["West"]
        self.assertTrue(st["online"])
        self.assertGreaterEqual(st["cumulative_total"] - base, 3)
        self.assertTrue(self.c.get("/api/video_feed/West", buffered=False).mimetype.startswith("multipart"))
        self.c.post("/api/source/West", json={"type": "simulation"})

    def test_unknown_road_rejected(self):
        self.assertEqual(self.c.post("/api/source/Mars", json={"type": "simulation"}).status_code, 404)


class TestAPIWithDatabase(unittest.TestCase):
    """Full stack with a real temporary SQLite file (skipped if SQLAlchemy is missing)."""
    @classmethod
    def setUpClass(cls):
        try:
            import sqlalchemy  # noqa
        except ImportError:
            raise unittest.SkipTest("SQLAlchemy not installed")
        import tempfile
        uri = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "api.db").replace("\\", "/")
        cls.app = create_app(use_db=True, start_engine=False, db_uri=uri)
        cls.c, cls.eng = cls.app.test_client(), cls.app.config["ENGINE"]
        assert cls.app.config["REPO"] is not None, "database failed to initialise"

    def test_analytics_and_history(self):
        a = self.c.get("/api/analytics").get_json()
        self.assertEqual(len(a["hourly"]), 24)
        self.assertEqual(len(a["peak_hours"]), 3)
        self.assertTrue(a["includes_sample_data"])
        h = self.c.get("/api/history?road=North").get_json()
        self.assertTrue(h and all(r["road"] == "North" for r in h))
        self.assertEqual(self.c.get("/api/history?date=bad").status_code, 400)

    def test_settings_persist_in_db(self):
        from backend.database import repository as repo
        self.assertEqual(self.c.post("/api/settings", json={"min_green": 13}).status_code, 200)
        self.assertEqual(repo.load_settings()["min_green"], 13)
        self.c.post("/api/settings", json={"min_green": 10})

    def test_emergency_events_are_stored(self):
        self.c.post("/api/emergency/simulate", json={"road": "South"})
        self.assertEqual(self.c.get("/api/emergency/history").get_json()[0]["status"], "ACTIVE")
        self.c.post("/api/emergency/clear")
        top = self.c.get("/api/emergency/history").get_json()[0]
        self.assertEqual((top["road"], top["status"]), ("South", "CLEARED"))

    def test_engine_persists_records(self):
        from database import models as m
        for _ in range(12):
            self.eng.tick(1.0)
        self.assertTrue(self.eng.db_ok, self.eng.db_error)
        self.assertTrue(self.c.get("/api/signals/history").get_json())
        self.assertGreater(m.Session().query(m.TrafficDensity).count(), 0)
        self.assertGreater(m.Session().query(m.TrafficHistory).filter_by(is_sample=False).count(), 0)

    def test_users_crud(self):
        r = self.c.post("/api/users", json={"username": "viva", "password": "secret1"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.c.post("/api/users", json={"username": "viva", "password": "secret1"}).status_code, 409)
        self.assertIn("viva", [u["username"] for u in self.c.get("/api/users").get_json()])
        self.assertTrue(self.c.delete(f"/api/users/{r.get_json()['id']}").get_json()["ok"])
        admin = [u for u in self.c.get("/api/users").get_json() if u["username"] == "admin"][0]
        self.assertFalse(self.c.delete(f"/api/users/{admin['id']}").get_json()["ok"])
        self.assertEqual(self.c.post("/api/users", json={"username": "x", "password": "123"}).status_code, 400)


class TestDatabase(unittest.TestCase):
    def test_database_layer(self):
        try:
            import sqlalchemy  # noqa
        except ImportError:
            self.skipTest("SQLAlchemy not installed")
        import tempfile
        from database.init_db import init_db
        from backend.database import repository as repo
        init_db(uri="sqlite:///" + os.path.join(tempfile.mkdtemp(), "t.db").replace("\\", "/"))
        self.assertEqual(repo.list_users()[0]["username"], "admin")
        eid = repo.start_emergency("North", "manual")
        self.assertEqual(repo.emergency_history()[0]["status"], "ACTIVE")
        repo.clear_emergency(eid)
        self.assertEqual(repo.emergency_history()[0]["status"], "CLEARED")
        repo.add_vehicle_counts("North", {"car": 3}, "simulation")
        repo.save_settings({"min_green": 15})
        self.assertEqual(repo.load_settings()["min_green"], 15)
        self.assertTrue(repo.analytics()["includes_sample_data"])
        self.assertTrue(repo.history_records(road="North"))
        uid = repo.create_user("bob", "secret1")
        self.assertTrue(repo.delete_user(uid))


if __name__ == "__main__":
    unittest.main()
