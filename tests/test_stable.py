"""2.1 stabilization paths: report damaged inputs, verify exports and avoid false freeze flags."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from h3studio.diagnostics import parse_picture
from h3studio.draft import create, draft
from h3studio.edit import edit
from h3studio.engine import local_run
from h3studio.health import health
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.util import StudioError
from tests.test_media import HAS_MEDIA, wav
from tests.test_planning import shoot


class Stable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "studio"

    def test_sensitive_detector(self):
        edl = {
            "frames": 192,
            "clips": [{"start": 0, "end": 192, "shot": "A", "fade_out": 0, "overlap": 0}],
        }
        log = """[freezedetect@motion @ 0] lavfi.freezedetect.freeze_start: 0
[freezedetect@motion @ 0] lavfi.freezedetect.freeze_end: 2.9
[freezedetect@motion @ 0] lavfi.freezedetect.freeze_start: 4
[freezedetect@still @ 0] lavfi.freezedetect.freeze_start: 4.1
[freezedetect@still @ 0] lavfi.freezedetect.freeze_end: 6.2
[freezedetect@motion @ 0] lavfi.freezedetect.freeze_end: 6.3
"""
        result = parse_picture(log, edl)
        self.assertEqual([e["kind"] for e in result["events"]], ["freeze"])
        self.assertEqual([e["kind"] for e in result["observations"]], ["motion"])
        self.assertEqual(result["events"][0]["frame"], 98)
        self.assertEqual(result["observations"][0]["frame"], 0)

    def test_missing_art_and_sound_reported_together(self):
        d = draft("A train.", seconds=3)
        d["assets"] = {
            "sky": {"kind": "location", "name": "A", "file": "assets/a.png", "rights": "test"},
            "wind": {"kind": "room", "name": "B", "file": "assets/b.wav", "rights": "test"},
        }
        d["room"] = {"asset": "wind"}
        d["chapters"][0]["shots"][0].update(mode="reference", scene="sky")
        f = create(self.root, d)
        p = f.root / "assets/a.png"
        p.write_bytes(b"planning fixture")
        with Ledger(f) as db:
            shoot(db)
            p.unlink()
            before = db.events_count()
            report = health(db, "sim")
            self.assertFalse(report["ok"])
            self.assertEqual(report["counts"], {"MISSING_INPUT": 1})
            self.assertEqual({r["asset"] for r in report["issues"]}, {"sky", "wind"})
            self.assertEqual(report["submitted"], 0)
            self.assertEqual(before, db.events_count())
            self.assertRaises(StudioError, Planner(db).plan)

    def test_rescue_older_candidate_and_block_reissue(self):
        f = create(self.root, draft("Hello.", seconds=2))
        with Ledger(f) as db:
            self.assertEqual(health(db, "sim")["state"], "PLAN")
            self.assertEqual(health(db, "local")["actions"][0]["action"], "ingest")
            job = shoot(db)["jobs"][0]
            alternative = shoot(db, redo=["S001"])["jobs"][0]
            (db.root / db.task(job["id"])["path"]).write_bytes(b"bad")
            report = health(db, "sim")
            self.assertEqual(report["candidates"]["S001"], alternative["id"])
            self.assertEqual(report["state"], "HOLD")
            self.assertEqual(db.heads("sim")["S001"], job["id"])
            p = Planner(db, "loop").plan()
            tx = db.reserve(p)
            report = health(db, "loop")
            self.assertEqual(report["outstanding"][0]["ticket"], tx["ticket"])
            self.assertEqual(report["actions"][0]["action"], "receive")

    @unittest.skipUnless(HAS_MEDIA, "CPU FFmpeg")
    def test_identical_export_skips_filters_only_after_verification(self):
        f = create(self.root, draft("Train.", seconds=2))
        with Ledger(f) as db:
            local_run(db, Planner(db).plan())
            self.assertEqual(health(db, "sim")["state"], "EDIT")
            first = edit(db, "sim", reuse=True)
            epoch = db.events_count()
            self.assertFalse(first["reused_export"])
            with patch("h3studio.edit._master", side_effect=AssertionError("unnecessary render")):
                second = edit(db, "sim", reuse=True)
            self.assertTrue(second["reused_export"])
            self.assertEqual(second["id"], first["id"])
            self.assertEqual(epoch, db.events_count())
            self.assertEqual(health(db, "sim", deep=True)["state"], "SIMULATION")
            Path(first["video"]).write_bytes(b"truncated")
            self.assertEqual(health(db, "sim")["issues"][0]["code"], "EXPORT_DAMAGED")
            repaired = edit(db, "sim", reuse=True)
            self.assertFalse(repaired["reused_export"])
            self.assertNotEqual(first["id"], repaired["id"])
            self.assertEqual(first["files"]["film.mp4"], repaired["files"]["film.mp4"])
            forced = edit(db, "sim", reuse=True, cache_mib=0)
            self.assertNotEqual(repaired["id"], forced["id"])

    @unittest.skipUnless(HAS_MEDIA, "CPU FFmpeg")
    def test_soundtrack_and_options_invalidate_only_the_master(self):
        d = draft("A train.", seconds=2)
        d["assets"]["tone"] = {
            "kind": "room",
            "name": "Test",
            "file": "assets/wind.wav",
            "rights": "test",
        }
        d["room"] = {"asset": "tone"}
        d["chapters"][0]["shots"][0]["caption"] = "Wind."
        f = create(self.root, d)
        path = f.root / "assets/wind.wav"
        wav(path)
        with Ledger(f) as db:
            local_run(db, Planner(db).plan())
            a = edit(db, "sim", reuse=True)
            b = edit(db, "sim", burn=False, reuse=True)
            self.assertNotEqual(a["id"], b["id"])
            wav(path, d=1.45)
            info = health(db, "sim")
            self.assertEqual(info["state"], "EDIT")
            self.assertIn(b["id"], info["stale_recent_cuts"])
            c = edit(db, "sim", burn=False, reuse=True)
            self.assertNotEqual(c["id"], b["id"])
            self.assertEqual(c["cache"]["reused_shots"], 1)

    @unittest.skipUnless(HAS_MEDIA, "CPU FFmpeg")
    def test_preview_returns_actionable_candidate_before_edit(self):
        from h3studio.cli import parser, preview
        from h3studio.film import Film
        from h3studio.project import revise
        from h3studio.selection import adopt

        d = draft("Dark platform.", seconds=2)
        f = create(self.root, d)
        opts = parser().parse_args(["preview", str(self.root)])
        with Ledger(f) as db:
            local_run(db, Planner(db).plan())
            original = db.heads("sim")
            d["chapters"][0]["shots"][0]["visual"] = "Morning sunlight at the station."
            revise(db, d, f.revision)
        with Ledger(Film.load(self.root)) as db:
            first = preview(db, opts)
            self.assertEqual(first["code"], "NEEDS_SELECTION")
            self.assertEqual(first["generated"], 1)
            self.assertFalse(first["applied"])
            again = preview(db, opts)
            self.assertEqual(again["generated"], 0)
            self.assertEqual(again["proposal"], first["proposal"])
            self.assertEqual(original, db.heads("sim"))
            adopt(db, "sim", ticket=again["ticket"], apply=again["proposal"]["approval"])
            self.assertEqual(preview(db, opts)["state"], "SIMULATION")
            self.assertTrue(preview(db, opts)["reused_export"])
