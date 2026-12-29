"""User journeys at the public JSON CLI and editor boundary. All inputs are local test data."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from h3studio import FPS, __version__
from h3studio.cli import main
from h3studio.draft import create, demo, draft
from h3studio.edit import edit
from h3studio.ledger import Ledger
from h3studio.media import ff
from h3studio.plan import Planner
from h3studio.speech import write_alignment
from h3studio.util import StudioError, digest, read_json, save
from tests.test_media import HAS_MEDIA, fixture

HAS_OTIO = importlib.util.find_spec("opentimelineio") is not None


class Journeys(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.p = self.base / "车 站 - rough cut"

    def call(self, *args, ok=True):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            rc = main([str(x) for x in args])
        d = json.loads(output.getvalue())
        self.assertEqual(rc, 0 if ok else 1, str(d)[:600])
        self.assertEqual(d["engine"], __version__)
        self.assertEqual(d["ok"], ok)
        return d

    def test_director_cycle(self):
        for args in [
            [],
            ["unknown"],
            ["simulate", self.p, "--only", "S1,"],
            ["edit", self.p, "--vo", "guide"],
        ]:
            self.assertEqual(self.call(*args, ok=False)["code"], "ARGUMENT")
        story = self.base / "script.txt"
        story.write_text("清晨的站台。时钟走动。", encoding="utf-8-sig")
        first = self.call(
            "new", self.p, "--story", story, "--title", "清晨", "--seconds", 10, "--aspect", "portrait"
        )
        self.assertEqual(first["shots"], 2)
        self.assertEqual(first["frames"], 240)
        self.assertEqual(self.call("check", self.p, "--media")["files"], {})
        self.assertEqual(self.call("schema")["schema"]["type"], "object")
        self.call("schema", "--out", self.base / "contract.json")
        self.assertEqual(read_json(self.base / "contract.json"), self.call("schema")["schema"])
        self.assertIn("清晨", self.call("board", self.p)["markdown"])
        data = read_json(self.p / "film.json")
        data["chapters"][0]["shots"][1]["caption"] = "五点整"
        save(self.base / "revision.json", data)
        newer = self.call(
            "revise", self.p, "--manifest", self.base / "revision.json", "--base", first["revision"]
        )
        self.assertFalse(newer["camera_changes"])
        self.assertEqual(
            self.call(
                "revise", self.p, "--revision", first["revision"], "--base", first["revision"], ok=False
            )["code"],
            "PLAN_CHANGED",
        )
        back = self.call("revise", self.p, "--revision", first["revision"], "--base", newer["revision"])
        self.assertEqual(back["revision"], first["revision"])
        self.assertTrue(self.call("history", self.p, "--limit", 1)["events"])
        self.assertEqual(self.call("history", self.p, "--limit", 0, ok=False)["code"], "LIMIT")
        self.assertEqual(self.call("check", self.base / "absent", ok=False)["ok"], False)

    def test_no_automatic_dispatch(self):
        self.call("new", self.p, "--demo")
        self.assertEqual(len(self.call("models")["models"]), 9)
        missing = self.call(
            "models", "--project", self.p, "--only", "lin", "--cache", self.base / "not-here", ok=False
        )
        self.assertEqual(set(missing["problems"]), {"encoder", "still", "still_vae"})
        self.assertFalse((self.base / "not-here").exists())
        self.assertEqual(self.call("models", "--verify", ok=False)["code"], "CACHE")
        self.assertEqual(self.call("models", "--only", "lin", ok=False)["code"], "SCOPE")
        scope = ["--backend", "h3", "--only", "lin"]
        quote = self.call("plan", self.p, *scope, "--graphs")
        self.assertTrue(quote["graphs"])
        self.assertFalse((self.p / "outbox").exists())
        self.assertEqual(
            self.call("packet", self.p, *scope, "--approve", "bad", ok=False)["code"], "APPROVAL"
        )
        tx = self.call("packet", self.p, *scope, "--approve", quote["approval"])
        missing = self.call("receive", self.p, tx["ticket"], self.base / "nonexistent", ok=False)
        tid = quote["jobs"][0]["id"]
        self.assertEqual(missing["states"], {tid: "AWAITING"})
        self.assertFalse((self.p / "inbox").exists())
        self.assertEqual(self.call("plan", self.p, *scope, ok=False)["code"], "UNSETTLED")
        self.call("lost", self.p, tid, "--reason", "offline fixture: verified not sent")
        self.assertGreater(self.call("status", self.p, "--backend", "h3")["usage"]["uncertain_s"], 0)
        self.assertEqual(self.call("align", self.p, "S02", ok=False)["code"], "MODE")
        self.assertTrue(Path(self.call("kit", self.base / "bundle")["runtime_file"]).exists())

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_preview_with_missing_voice(self):
        data = draft("Lights up.", seconds=2)
        data["chapters"][0]["shots"][0]["speech"] = {
            "mode": "voiceover",
            "text": "灯亮了",
            "source": "system",
        }
        create(self.p, data)
        with (
            patch("h3studio.speech.say_system", side_effect=StudioError("PROCESS", "not installed")),
            patch("h3studio.edit.available_font", return_value=None),
        ):
            r = self.call("preview", self.p, ok=False)
        self.assertEqual(r["state"], "HOLD")
        self.assertEqual(len(r["notices"]), 2)
        self.assertEqual(r["generated"], 1)
        self.assertTrue(Path(r["video"]).is_file() and Path(r["board"]).is_file())
        self.assertTrue(Path(r["files"]["captions.srt"]).is_file())
        self.assertEqual(self.call("preview", self.p, "--demo", ok=False)["code"], "EXISTS")
        self.assertEqual(
            self.call("preview", self.p, "--voices", "guide", "--sidecar-only", ok=False)["generated"], 0
        )

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_remote_approval_binds_local_post_but_does_not_send_it(self):
        from tests.test_media import wav

        data = draft("Light.", seconds=2)
        data["assets"]["track"] = {
            "kind": "room",
            "name": "Test",
            "file": "assets/track.wav",
            "rights": "generated test signal",
        }
        data["room"] = {"asset": "track"}
        create(self.p, data)
        self.assertEqual(self.call("plan", self.p, "--backend", "h3", ok=False)["code"], "MISSING_ASSET")
        track = self.p / "assets" / "track.wav"
        wav(track)
        a = self.call("plan", self.p, "--backend", "h3")
        wav(track, d=0.9)
        b = self.call("plan", self.p, "--backend", "h3")
        self.assertNotEqual(a["approval"], b["approval"])
        self.assertEqual(a["jobs"], b["jobs"])
        self.assertEqual(
            self.call("packet", self.p, "--backend", "h3", "--approve", a["approval"], ok=False)["code"],
            "APPROVAL",
        )
        ready = self.call("packet", self.p, "--backend", "h3", "--approve", b["approval"])
        self.assertFalse(list(Path(ready["folder"]).rglob("*.wav")))
        self.assertEqual(read_json(Path(ready["folder"]) / "packet.json")["sources"], {})

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_clip_approval_and_restore(self):
        d = draft("City. Dawn.", seconds=7)
        a, b = d["chapters"][0]["shots"]
        a.update(transition="dissolve", overlap=9, frames=a["frames"] + 9, caption="Dawn")
        b.update(trim=3, speed=1.2, caption="Here")
        src = self.base / "story.json"
        save(src, d)
        self.call("new", self.p, "--manifest", src)
        one = self.call("simulate", self.p, "--only", a["id"])
        original = one["rendered"][0]
        self.assertEqual(self.call("edit", self.p, ok=False)["code"], "STALE")
        result = self.call("simulate", self.p)
        self.assertEqual(result["skipped"], [a["id"]])
        args = ["--otio"] if HAS_OTIO else []
        cut = self.call("edit", self.p, "--sidecar-only", *args)
        self.assertEqual(cut["frames"], 7 * FPS)
        self.assertEqual(cut["qc"]["cues"], 2)
        self.assertEqual(cut["state"], "SIMULATION")
        self.assertTrue(cut["qc"]["media"]["simulation"])
        different = self.base / "different"
        self.call("new", different, "--idea", "Empty", "--seconds", 2)
        self.assertEqual(
            self.call("ingest", different, "S001", cut["video"], ok=False)["code"], "SIM_SOURCE"
        )
        self.assertEqual(
            self.call(
                "deliver",
                self.p,
                cut["id"],
                "--reviewer",
                "QA",
                "--checks",
                "story",
                "--video-sha",
                cut["files"]["film.mp4"],
                ok=False,
            )["code"],
            "NO_RELEASE",
        )
        if HAS_OTIO:
            import urllib.parse

            import opentimelineio as otio

            timeline = otio.adapters.read_from_file(str(self.p / cut["folder"] / "timeline.otio"))
            self.assertEqual(timeline.duration().value, 7 * FPS)
            clips = list(timeline.find_clips())
            self.assertEqual([x.name for x in clips], [a["id"], b["id"]])
            self.assertAlmostEqual(clips[1].effects[0].time_scalar, 1.2)
            self.assertEqual(clips[1].source_range.start_time.value, 3)
            url = clips[0].media_reference.target_url
            self.assertTrue(urllib.parse.unquote(url).endswith(original["file"]))
            self.assertFalse(urllib.parse.urlparse(url).scheme)
            self.assertEqual(
                (self.p / cut["folder"] / urllib.parse.unquote(url)).resolve(), self.p / original["file"]
            )
        new = self.call("simulate", self.p, "--redo", a["id"])["rendered"][0]
        self.assertFalse(new["selected"])
        metrics = self.call("report", self.p)
        self.assertEqual(metrics["selected_s"], 7)
        self.assertEqual(metrics["accepted_s"], 0)
        self.assertEqual(metrics["additional_attempts"], 1)
        self.assertGreater(metrics["ready_raw_s"], metrics["selected_s"])
        self.assertIsNone(metrics["accepted_s_per_estimated_cu"])
        board = self.call("board", self.p, "--html")
        self.assertEqual(board["cut"], cut["id"])
        save(
            self.base / "notes.json",
            {
                "format": "h3-review-1",
                "revision": cut["revision"],
                "project": d["id"],
                "backend": "sim",
                "cut": cut["id"],
                "items": [{"shot": a["id"], "note": "Hold the look.", "take": original["take"]}],
            },
        )
        self.assertEqual(self.call("notes", self.p, self.base / "notes.json")["submitted"], 0)
        self.call("choose", self.p, new["take"], "--reason", "first comparison")
        self.assertFalse(self.call("status", self.p)["exports"][0]["inputs_current"])
        self.assertIsNone(self.call("board", self.p, "--html")["cut"])
        self.assertEqual(self.call("notes", self.p, self.base / "notes.json", ok=False)["code"], "STALE")
        self.call("choose", self.p, original["take"])
        self.assertEqual(self.call("board", self.p, "--html")["cut"], cut["id"])
        archive = self.base / "backup.zip"
        packed = self.call("snapshot", self.p, archive)
        restored = self.base / "return"
        self.call("restore", archive, restored, "--sha256", packed["sha256"])
        self.assertFalse(self.call("simulate", restored)["rendered"])
        self.assertEqual(self.call("board", restored, "--html")["cut"], cut["id"])
        self.assertEqual(digest(restored / cut["folder"] / "film.mp4"), cut["files"]["film.mp4"])
        # A corrupt take stays visible to diagnosis but cannot be edited.
        (restored / original["file"]).write_bytes(b"")
        self.assertEqual(self.call("status", restored)["units"][a["id"]], "CORRUPT")
        self.assertEqual(self.call("edit", restored, ok=False)["code"], "STALE")

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_loop_with_image_and_tail(self):
        data = draft("Dock at night. Dawn.", seconds=7)
        data["assets"]["dock"] = {"kind": "location", "name": "Dock", "design": "Empty pier"}
        a, b = data["chapters"][0]["shots"]
        a.update(mode="reference", scene="dock")
        b.update(mode="continue", scene="dock")
        b["from"] = a["id"]
        create(self.p, data)
        with patch("socket.socket", side_effect=AssertionError("network is not part of simulation")):
            first = self.call("loop", self.p, "--casting")
            second = self.call("loop", self.p)
            self.assertEqual((first["submitted"], second["submitted"]), (1, 2))
            self.assertTrue(all(x == "READY" for x in second["states"].values()))
            self.assertEqual(self.call("loop", self.p)["submitted"], 0)
            self.assertEqual(self.call("status", self.p, "--backend", "h3")["usage"]["jobs"], 0)
            self.assertEqual(self.call("status", self.p)["usage"]["jobs"], 0)
            self.assertEqual(self.call("edit", self.p, "--backend", "loop")["state"], "SIMULATION")

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_native_timing_requires_evidence(self):
        # No actual person or speech used. Exercise evidence mechanics with an injected ASR response.
        d = draft("Light.", seconds=2)
        d["assets"]["performer"] = {
            "kind": "actor",
            "name": "A",
            "file": "assets/figure.png",
            "rights": "test",
        }
        shot = d["chapters"][0]["shots"][0]
        shot.update(
            mode="reference",
            positions={"performer": {"zone": "center", "facing": "camera"}},
            speech={"mode": "native", "actor": "performer", "text": "Light", "language": "English"},
        )
        f = create(self.p, d)
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "color=size=100x100",
                "-frames:v",
                "1",
                "-update",
                "1",
                self.p / "assets" / "figure.png",
            ]
        )
        src = self.base / "fixture.mp4"
        fixture(src, d=2)
        job = self.call("ingest", self.p, "S001", src)["rendered"][0]
        with Ledger(f) as db:
            row = db.task(job["take"])
            r = edit(db, "local", burn=False)
            self.assertIn("UNKNOWN_TIMING_S001", r["issues"])
            self.assertEqual(r["state"], "HOLD")

            def recognize(path, lang):
                self.assertTrue(path.is_file())
                self.assertEqual(lang, "English")
                return {"text": "Light.", "words": [{"text": "Light", "start": 0.25, "end": 0.95}]}

            self.assertRaises(
                StudioError,
                write_alignment,
                f,
                "S001",
                row,
                recognize=lambda *a: {**recognize(*a), "text": "Other"},
            )
            self.assertEqual(write_alignment(f, "S001", row, recognize=recognize)["range"], (6, 23))
            self.assertFalse(db.post_current(r))
            cut = edit(db, "local", burn=False)
            self.assertEqual(cut["state"], "REVIEW")
            self.assertEqual(
                read_json(self.p / cut["folder"] / "timeline.json")["clips"][0]["raw_frames"], 48
            )
            self.assertIn(
                "00:00:00,250 --> 00:00:00,958",
                (self.p / cut["folder"] / "captions.srt").read_text("utf-8"),
            )
            self.assertFalse(Planner(db, "local").plan()["jobs"])

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_demo_art_is_decodable(self):
        create(self.p, demo())
        rendered = self.call("simulate", self.p)["rendered"]
        self.assertEqual(len(rendered), 10)
        self.assertTrue(all(r["technical"] == "PASS" for r in rendered))
        self.assertEqual(self.call("board", self.p, "--html")["cut"], None)
        self.assertEqual(
            self.call(
                "ingest",
                self.p,
                "lin",
                self.p / next(r["file"] for r in rendered if r["unit"] == "lin"),
                ok=False,
            )["code"],
            "SIM_SOURCE",
        )
