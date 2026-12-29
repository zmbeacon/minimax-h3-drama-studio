"""Budget windows, deterministic scopes and explicit boundaries between batches."""

import tempfile
import unittest
from pathlib import Path

from h3studio.batches import next_batch
from h3studio.draft import create, demo, draft
from h3studio.ledger import Ledger
from h3studio.plan import Planner, confirm
from h3studio.util import StudioError
from tests.test_planning import pretend_done


class RollingBatch(unittest.TestCase):
    def open(self, data):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        f = create(Path(folder.name) / "project", data)
        db = Ledger(f).__enter__()
        self.addCleanup(db.__exit__, None, None, None)
        return db

    def finish(self, db, p):
        confirm(db, p, p["approval"])
        t = db.reserve(p)
        for job in t["jobs"]:
            pretend_done(db, job, cost=job["estimate_s"])

    def test_assets_then_budget_then_complete(self):
        db = self.open(demo())
        first, evidence = next_batch(Planner(db, "h3"))
        self.assertEqual(evidence["phase"], "design")
        self.assertEqual(evidence["boundary"], "REVIEW_DESIGN")
        self.assertEqual(evidence["forecast"]["estimated_batches"], 3)
        self.assertEqual(evidence["forecast"]["estimated_s"], 2885)
        self.assertIsNone(evidence["forecast"]["estimated_cu"])
        self.assertFalse(db.usage()["jobs"])
        self.finish(db, first)
        next_plan, next_step = next_batch(Planner(db, "h3"))
        self.assertEqual(next_step["boundary"], "WALL_LIMIT")
        self.assertEqual(next_step["units"], ["S01", "S02", "S03", "S04", "S05"])
        self.assertNotIn("still", next_plan["models"])
        self.finish(db, next_plan)
        last, last_step = next_batch(Planner(db, "h3"))
        self.assertEqual(last_step["units"], ["S06"])
        self.finish(db, last)
        empty, finished = next_batch(Planner(db, "h3"))
        self.assertFalse(empty["jobs"])
        self.assertEqual(finished["phase"], "complete")
        self.assertEqual(finished["forecast"]["estimated_s"], 0)

    def test_next_chapter_is_a_real_scope(self):
        db = self.open(demo())
        p, batch = next_batch(Planner(db, "loop"), "C01")
        self.finish(db, p)
        p, batch = next_batch(Planner(db, "loop"), "C01")
        self.assertEqual(batch["units"], ["S01", "S02", "S03"])
        self.finish(db, p)
        self.assertFalse(next_batch(Planner(db, "loop"), "C01")[0]["jobs"])
        self.assertEqual(next_batch(Planner(db, "loop"), "C02")[1]["units"], ["S04", "S05", "S06"])
        self.assertFalse(db.usage("h3")["jobs"])

    def test_held_allowance_and_no_backdoor_retry(self):
        f = draft("One long evening.", seconds=60)
        f["policy"] = {"cu_per_hour": 12, "max_project_cu": 1.5}
        db = self.open(f)
        p, b = next_batch(Planner(db, "h3"))
        self.assertFalse(b["forecast"]["can_fit_project_estimate"])
        self.assertEqual(b["boundary"], "CU_LIMIT")
        self.assertLessEqual(p["estimate"]["with_setup_s"], 450)
        db.reserve(p)
        with self.assertRaises(StudioError) as caught:
            next_batch(Planner(db, "h3"))
        self.assertEqual(caught.exception.code, "UNSETTLED")

    def test_count_cap_and_oversized_first_job(self):
        f = draft("A.", seconds=120)
        f["policy"] = {"max_shots_per_batch": 2}
        db = self.open(f)
        p, b = next_batch(Planner(db, "loop"))
        self.assertEqual(len(p["jobs"]), 2)
        self.assertEqual(b["boundary"], "BATCH_LIMIT")
        self.assertEqual(b["forecast"]["estimated_batches"], 10)
        f["policy"] = {"max_gpu_seconds": 90}
        db = self.open(f)
        with self.assertRaises(StudioError) as caught:
            next_batch(Planner(db, "h3"))
        self.assertEqual(caught.exception.code, "WALL_LIMIT")
        self.assertEqual(db.usage()["jobs"], 0)

    def test_one_hour_data_only(self):
        db = self.open(draft("Dawn.", seconds=3600))
        plan, b = next_batch(Planner(db, "h3"))
        self.assertEqual(b["remaining_before"], 600)
        self.assertTrue(1 <= len(plan["jobs"]) <= 10)
        self.assertGreater(b["forecast"]["estimated_batches"], 60)
        self.assertFalse(db.usage()["jobs"])
