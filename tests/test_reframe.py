"""Independent social-format exports keep timing and compressed audio unchanged."""

import tempfile
import unittest
from pathlib import Path

from h3studio.cli import dispatch, parser
from h3studio.draft import create, draft
from h3studio.edit import edit
from h3studio.engine import local_run
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.reframe import audio_digest, crop_path, reframe
from h3studio.util import StudioError, digest, read_json, save
from tests.test_media import HAS_MEDIA


class Focus(unittest.TestCase):
    def setUp(self):
        self.edl = {
            "size": [1920, 1080],
            "frames": 240,
            "clips": [{"shot": "A", "start": 0}, {"shot": "B", "start": 111}],
        }

    def test_exact_crop_positions_and_script(self):
        w, h, points, commands = crop_path(self.edl, (720, 1280), {"A": [[0, 0, 0], [110, 1, 1]]})
        self.assertEqual(w * 16, h * 9)
        self.assertEqual((points[0]["left"], points[0]["top"]), (0, 0))
        self.assertEqual((points[1]["left"] + w, points[1]["top"] + h), (1920, 1080))
        self.assertEqual(points[2]["frame"], 111)
        self.assertEqual(points[2]["left"], (1920 - w) // 2)
        self.assertIn("crop@h3 x", commands)
        self.assertEqual(commands.count(";"), 3)
        self.assertNotIn("shot", commands)

    def test_no_filter_strings_or_out_of_range_ticks(self):
        for value in (
            "expression",
            {},
            [],
            [[1, 0.3, 0.6]],
            [[0, 1.5, 0]],
            [[0, True, 0.2]],
            [[0, 0.5, "x"]],
            [[0, 0.5, 0.5], [0, 0.6, 0.6]],
            [[0, 0.5, 0.5], [111, 0.5, 0.6]],
        ):
            with self.subTest(value=value), self.assertRaises(StudioError):
                crop_path(self.edl, (720, 1280), {"A": value})
        with self.assertRaises(StudioError):
            crop_path(self.edl, (720, 720), {"C": [[0, 0.5, 0.5]]})


@unittest.skipUnless(HAS_MEDIA, "Needs FFmpeg")
class PictureLocked(unittest.TestCase):
    def test_cpu_tools(self):
        for args in (
            ["--task", "reframe"],
            ["--task", "kite"],
            ["--task", "edit", "--stems"],
            ["--task", "scan"],
        ):
            result = dispatch(parser().parse_args(["doctor", *args]))
            self.assertTrue(result["ok"], result["missing"])
            self.assertFalse(result["gpu"] or result["network"])

    def test_reframe_complete_and_mobile(self):
        with tempfile.TemporaryDirectory() as name:
            home = Path(name)
            data = draft("Red balloon.", seconds=2)
            data["chapters"][0]["shots"][0].update(caption="A balloon.")
            data["translations"] = {"en": {"S001": "Red balloon."}, "fr": {"S001": "Un ballon."}}
            f = create(home / "movie", data)
            with Ledger(f) as db:
                local_run(db, Planner(db).plan())
                burned = edit(db, "sim")
                with self.assertRaises(StudioError) as err:
                    reframe(db, burned["id"], home / "repeat", aspect="portrait")
                self.assertEqual(err.exception.code, "NEED_CLEAN")
                clean = edit(db, "sim", burn=False)
                stream = audio_digest(Path(clean["video"]))
                epoch = db.events_count()
                old = db.heads("sim")
                for fit, aspect in [("blur", "portrait"), ("pad", "square")]:
                    dest = home / fit
                    r = reframe(db, clean["id"], dest, fit=fit, aspect=aspect, burn=False, language="en")
                    self.assertEqual(r["state"], "SIMULATION")
                    self.assertEqual(r["audio_stream_sha256"], stream)
                    self.assertEqual(r["source_sha256"], clean["files"]["film.mp4"])
                    self.assertEqual(read_json(dest / "qc.json")["media"]["frames"], 48)
                    self.assertEqual(r["submitted"], 0)
                    self.assertNotIn("Un ballon.", (dest / "captions.srt").read_text("utf-8"))
                    self.assertIn("Red balloon.", (dest / "captions.vtt").read_text("utf-8"))
                    self.assertRaises(StudioError, reframe, db, clean["id"], dest, aspect=aspect)
                self.assertEqual(db.events_count(), epoch)
                self.assertEqual(db.heads("sim"), old)
                self.assertRaises(
                    StudioError, reframe, db, clean["id"], home / "bad", aspect="portrait", focus={}
                )
                self.assertRaises(
                    StudioError, reframe, db, clean["id"], f.root / "bad", aspect="portrait"
                )
            save(home / "framing.json", {"S001": [[0, 0.4, 0.5], [39, 0.6, 0.5]]})
            dest = home / "new ratio"
            r = dispatch(
                parser().parse_args(
                    [
                        "reframe",
                        str(f.root),
                        clean["id"],
                        str(dest),
                        "--fit",
                        "cover",
                        "--aspect",
                        "portrait",
                        "--focus",
                        str(home / "framing.json"),
                        "--subtitle-lang",
                        "fr",
                    ]
                )
            )
            self.assertTrue(r["ok"], r["issues"])
            self.assertTrue(r["burned"])
            self.assertEqual(r["size"], (720, 1280))
            self.assertEqual(r["audio_stream_sha256"], stream)
            self.assertEqual(r["files"]["film.mp4"], digest(Path(r["video"])))
            self.assertFalse((dest / "framing.txt").exists())
            self.assertEqual(digest(Path(clean["video"])), clean["files"]["film.mp4"])
