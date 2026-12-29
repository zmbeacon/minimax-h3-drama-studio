import tempfile
import unittest
from pathlib import Path

from h3studio.draft import create, demo, draft
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.plan import Planner, confirm
from h3studio.util import StudioError, digest, save


def pretend_done(db, job, cost=0):
    if db.task(job["id"])["state"] == "QUEUED":
        db.start_local(job["id"])
    p = db.root / (job["id"] + ".fake")
    p.write_bytes(job["key"].encode())
    db.finish(job["id"], "READY", path=p.name, checksum=digest(p), report={"verdict": "PASS"}, cost=cost)
    return p


def shoot(db, backend="sim", **kw):
    plan = Planner(db, backend).plan(**kw)
    if plan["jobs"]:
        ticket = db.reserve(plan)
        for job in ticket["jobs"]:
            pretend_done(db, job)
    return plan


class LedgerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "片 场"
        self.film = create(self.root, demo())

    def set_film(self, x):
        save(self.root / "film.json", x, replace=True)
        self.film = Film.load(self.root)

    def code(self, want, fun, *args, **kw):
        with self.assertRaises(StudioError) as r:
            fun(*args, **kw)
        self.assertEqual(r.exception.code, want, str(r.exception))

    def test_only_means_only(self):
        self.set_film(draft("无人车从远处驶来。", seconds=120))
        with Ledger(self.film) as db:
            shoot(db, only=self.film.scope()[:6])
            ids = db.heads("sim")
            redo = shoot(db, redo=["S004"])
            self.assertEqual([x["unit"] for x in redo["jobs"]], ["S004"])
            self.assertEqual(db.heads("sim"), ids)
            self.assertEqual(len(Planner(db).plan()["jobs"]), 14)
            self.assertEqual(Planner(db).plan(only=["S004"])["jobs"], [])
            self.code("SCOPE", Planner(db).plan, only=[])
            self.code("UNKNOWN_UNIT", Planner(db).plan, only=["S099"])

    def test_missing_deps_no_credit(self):
        with Ledger(self.film) as db:
            self.code("NEEDS_INPUT", Planner(db).plan, only=["S04"])
            self.code("NEEDS_INPUT", Planner(db).plan, redo=["S05"])
            self.code("CAST_FIRST", Planner(db, "h3").plan)
            self.assertEqual(db.usage()["jobs"], 0)

    def test_return_to_old_take(self):
        with Ledger(self.film) as db:
            shoot(db)
            old = db.heads("sim")
            redo = shoot(db, redo=["S04"])
            candidate = redo["jobs"][0]
            self.assertEqual(redo["affected"], ["S05"])
            self.assertNotEqual(candidate["camera"]["seed"], self.film.compiled("S04")["seed"])
            self.assertEqual(Planner(db).plan()["jobs"], [])
            result = Planner(db).choose(candidate["id"])
            self.assertEqual(result["needs_review"], ["S05"])
            self.assertEqual([i["unit"] for i in Planner(db).plan()["jobs"]], ["S05"])
            Planner(db).choose(old["S04"])
            self.assertEqual(db.heads("sim"), old)
            self.assertEqual(Planner(db).plan()["jobs"], [])
            self.code("WRONG_CHANNEL", Planner(db, "local").choose, candidate["id"])

    def test_zero_byte_never_skipped(self):
        with Ledger(self.film) as db:
            shoot(db)
            key = db.heads("sim")["S01"]
            p = db.verified_path(db.task(key))
            p.write_bytes(b"")
            self.assertEqual(Planner(db).inspect()["S01"], "CORRUPT")
            self.assertEqual(len(Planner(db).plan()["jobs"]), 1)
            self.code("CORRUPT", Planner(db).choose, key)

    def test_change_shot_reuses_rest(self):
        with Ledger(self.film) as db:
            shoot(db)
            old = db.heads("sim")
            old_revision = self.film.revision
        e = demo()
        e["chapters"][1]["shots"][0]["visual"] = "A different move."
        self.set_film(e)
        with Ledger(self.film) as db:
            self.assertEqual(db.revision(old_revision), demo())
            plan = shoot(db)
            self.assertEqual([j["unit"] for j in plan["jobs"]], ["S04", "S05"])
            self.assertEqual(old, db.heads("sim"))
            self.code("CHOOSE_AVAILABLE", Planner(db).plan)
            self.code("STALE", Planner(db).choose, old["S04"])
            for job in plan["jobs"]:
                Planner(db).choose(job["id"])
            self.assertFalse(Planner(db).plan()["jobs"])
        e["chapters"][1]["shots"][1]["caption"] = "只改字幕"
        self.set_film(e)
        with Ledger(self.film) as db:
            self.assertFalse(Planner(db).plan()["jobs"])

    def test_approval_stamp(self):
        with Ledger(self.film) as db:
            plan = Planner(db, "h3").plan(casting=True)
            self.code("APPROVAL", confirm, db, plan, "false")
            confirm(db, plan, plan["approval"])
            again = Planner(db, "h3").plan(casting=True)
            self.assertEqual(plan, again)
            db.reserve(plan)
            self.code("PLAN_CHANGED", db.reserve, again)
            self.code("UNSETTLED", Planner(db, "h3").plan, casting=True)

    def test_unknown_and_quota(self):
        with Ledger(self.film) as db:

            def make():
                t = Planner(db, "h3").plan(only=["lin"])
                db.reserve(t)
                return t["jobs"][0]["id"]

            key = make()
            db.finish(key, "UNKNOWN")
            self.code("UNSETTLED", make)
            db.abandon(key, "checked the project receipts")
            self.assertGreater(db.usage()["uncertain_s"], 0)
            self.code("TERMINAL", db.finish, key, "FAILED")
            db.finish(make(), "FAILED", cost=5.2)
            db.finish(make(), "REJECTED", cost=9.5)
            self.code("RETRY_LIMIT", make)
            self.assertAlmostEqual(db.usage()["observed_s"], 14.7)

    def test_unreleased_simulation(self):
        with Ledger(self.film) as db:
            p = Planner(db).plan(only=["lin", "shan"])
            db.reserve(p)
            self.code("NOT_STARTED", db.finish, p["jobs"][1]["id"], "FAILED")
            db.start_local(p["jobs"][0]["id"])
            self.code("NOT_QUEUED", db.start_local, p["jobs"][0]["id"])
            self.code("BUSY", Ledger(self.film).__enter__)
        with Ledger(self.film) as db:
            self.assertEqual(db.task(p["jobs"][0]["id"])["state"], "FAILED")
            self.assertEqual(db.task(p["jobs"][1]["id"])["state"], "CANCELLED")
            self.assertEqual(
                [j["variation"] for j in Planner(db).plan(only=["lin", "shan"])["jobs"]], [1, 0]
            )
            shoot(db, only=["lin"])
            self.assertEqual(len(db.heads("sim")), 1)
            self.assertEqual(db.heads("h3"), {})

    def test_change_source_asset(self):
        p = self.root / "assets" / "port.jpg"
        p.write_bytes(b"before")
        e = demo()
        e["assets"]["port"] = {
            "kind": "location",
            "name": "port",
            "file": "assets/port.jpg",
            "rights": "test",
        }
        self.set_film(e)
        with Ledger(self.film) as db:
            shoot(db)
            p.write_bytes(b"after")
            self.assertEqual([j["unit"] for j in Planner(db).plan()["jobs"]], ["S01", "S06"])

    def test_limits(self):
        e = demo()
        e["policy"] = {"max_gpu_seconds": 30}
        self.set_film(e)
        with Ledger(self.film) as db:
            self.code("WALL_LIMIT", Planner(db, "h3").plan, casting=True)
        e["policy"] = {"cu_per_hour": 8, "max_project_cu": 0.2}
        self.set_film(e)
        with Ledger(self.film) as db:
            self.code("CU_LIMIT", Planner(db, "h3").plan, casting=True)
            shoot(db)
            self.assertEqual(db.usage()["jobs"], 0)

    def test_previous_sessions_reserve_allowance(self):
        d = demo()
        d["policy"] = {"cu_per_hour": 12, "max_project_cu": 4, "max_gpu_seconds": 3600}
        self.set_film(d)
        with Ledger(self.film) as db:
            p = Planner(db, "h3").plan(only=["lin"])
            self.assertEqual(p["estimate"]["wall_limit_s"], 1200)
            t = db.reserve(p)
            self.assertEqual(db.usage()["budget_basis_cu"], 4)
            self.assertEqual(db.usage()["held_sessions"], 1)
            self.code("CU_LIMIT", Planner(db, "h3").plan, only=["shan"])
            db.observe_session(t["ticket"], 450)
            db.observe_session(t["ticket"], 110)
            db.finish(p["jobs"][0]["id"], "FAILED", cost=200)
            self.assertEqual(db.usage()["budget_basis_s"], 450)
            self.assertEqual(db.usage()["observed_s"], 200)
            self.assertEqual(Planner(db, "h3").plan(only=["shan"])["estimate"]["wall_limit_s"], 750)
        d["policy"]["cu_per_hour"] = 6
        self.set_film(d)
        with Ledger(self.film) as db:
            nxt = Planner(db, "h3").plan(only=["shan"])
            self.assertEqual(nxt["estimate"]["prior_budget_cu"], 1.5)
            self.assertEqual(nxt["estimate"]["wall_limit_s"], 1500)

    def test_simulator_cannot_consume_real_budget(self):
        d = demo()
        d["policy"] = {"cu_per_hour": 8, "max_project_cu": 100, "max_gpu_seconds": 7200}
        self.set_film(d)
        with Ledger(self.film) as db:
            p = Planner(db, "loop").plan(only=["lin"])
            self.assertTrue(p["estimate"]["simulated"])
            self.assertEqual(p["estimate"]["wall_limit_s"], 1800)
            db.reserve(p)
            self.assertEqual(db.usage("h3")["budget_basis_cu"], 0)
            self.assertEqual(db.usage("loop")["budget_basis_cu"], 4)
