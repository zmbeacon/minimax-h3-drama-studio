"""Capacity checks never reserve or read any real model unless a cache is passed."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from h3studio.cli import dispatch, parser
from h3studio.draft import create, draft, minute
from h3studio.h3 import WEIGHTS
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.preflight import GIB, SIZES, model_bytes, preflight
from h3studio.util import StudioError


class Estimates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "movie"
        self.f = create(self.root, minute())
        with Ledger(self.f) as db:
            self.plan = Planner(db, "h3").plan(casting=True)
            self.events = db.events_count()

    def test_pinned_catalogue_integrity(self):
        self.assertEqual(set(WEIGHTS), set(SIZES))
        self.assertEqual(model_bytes(WEIGHTS), 121212900866)
        self.assertEqual(model_bytes(self.plan["models"]), 49289162266)
        with patch.dict(SIZES, {"fast": {**SIZES["fast"], "sha256": "unrelated"}}):
            self.assertRaises(StudioError, model_bytes, ["fast"])

    def test_default_scenario_is_not_authorization(self):
        p = dispatch(parser().parse_args(["preflight", str(self.root)]))
        self.assertEqual(p["state"], "ESTIMATE_ONLY")
        self.assertEqual(len(p["units"]), 4)
        self.assertEqual(p["submitted"], 0)
        self.assertFalse(p["gpu"] or p["network"])
        self.assertNotIn("approval", p)
        for name in ("copy_s", "projected_s", "projected_cu", "time_disk_prefix"):
            self.assertIsNone(p[name])
        self.assertEqual(p["minimum_read_mib_s"], 48.97)
        self.assertEqual(p["required_free_bytes_after_provision"], 49289162266 + 3 * GIB)
        self.assertFalse((self.root / "outbox").exists())
        with Ledger(self.f) as db:
            self.assertEqual(self.events, db.events_count())
            self.assertEqual(db.usage()["jobs"], 0)

    def test_slow_copy_uses_smaller_prefix_for_advice_only(self):
        a = preflight(self.plan, read_mib_s=50, free_gib=60)
        self.assertEqual(a["copy_s"], 941)
        self.assertEqual(a["margin_s"], 19)
        self.assertEqual(a["time_disk_prefix"], a["units"])
        b = preflight(self.plan, read_mib_s=40, free_gib=60, cu_per_hour=4, available_cu=4)
        self.assertEqual(b["state"], "BLOCKED")
        self.assertIn("TIME_OR_CU", b["blocked"])
        self.assertEqual(b["time_disk_prefix"], b["units"][:2])
        c = preflight(self.plan, read_mib_s=100, free_gib=20)
        self.assertEqual(c["blocked"], ["VM_DISK"])
        self.assertEqual(c["time_disk_prefix"], [])
        d = preflight(self.plan, read_mib_s=100, cu_per_hour=4, available_cu=0.5)
        self.assertEqual(d["wall_s"], 450)
        self.assertIn("TIME_OR_CU", d["blocked"])
        self.assertIsNone(d["minimum_read_mib_s"])
        self.assertAlmostEqual(d["projected_cu"], d["projected_s"] / 900, places=5)

    def test_wrong_length_and_absent_cache_do_not_count_as_verified(self):
        cache = self.root.parent / "fixture"
        file = cache / WEIGHTS["encoder"]["path"]
        file.parent.mkdir(parents=True)
        file.write_bytes(b"test only")
        old = file.stat().st_mtime_ns
        a = preflight(self.plan, cache=cache)
        self.assertEqual(a["models"]["encoder"]["state"], "WRONG_SIZE")
        self.assertEqual(a["models"]["still"]["state"], "MISSING")
        b = preflight(self.plan, cache=cache, verify=True)
        self.assertIn("CACHE_MISMATCH_encoder", b["blocked"])
        self.assertFalse(b["verified_cache"])
        self.assertEqual(file.stat().st_mtime_ns, old)
        self.assertEqual(len(list(cache.rglob("*"))), 2)

    def test_invalid_scenario_and_no_work(self):
        for opts in (
            {"available_cu": 1},
            {"read_mib_s": 0},
            {"setup_s": -1},
            {"free_gib": float("nan")},
            {"verify": True},
        ):
            self.assertRaises(StudioError, preflight, self.plan, **opts)
        f = create(self.root.parent / "empty", draft("Alone."))
        with Ledger(f) as db:
            plan = Planner(db, "h3").plan(casting=True)
            self.assertEqual(preflight(plan)["state"], "NO_WORK")
            self.assertEqual(preflight(plan)["projected_s"], 0)
            self.assertRaises(StudioError, preflight, Planner(db).plan())
