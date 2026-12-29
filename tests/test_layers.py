"""Real CPU composites with sample-exact effects and local caption proposals."""

import importlib.util
import tempfile
import unittest
import wave
import zipfile
from copy import deepcopy
from pathlib import Path

from h3studio.board import feedback, notes, screening
from h3studio.cli import dispatch, parser
from h3studio.draft import create, draft
from h3studio.edit import edit, verify_cut
from h3studio.effects import effect_bus
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.media import check_asset, ff, probe, waveform
from h3studio.plan import Planner
from h3studio.util import StudioError, digest, read_json, save
from tests.test_media import HAS_MEDIA


def example():
    d = draft("The drifting balloon.", seconds=4)
    d["assets"] = {
        key: {
            "kind": kind,
            "name": key,
            "rights": "test signals",
            "file": f"assets/{key}." + ("png" if kind == "prop" else "wav"),
        }
        for key, kind in [
            ("sky", "prop"),
            ("dot", "prop"),
            ("spark", "prop"),
            ("voice", "voice"),
            ("tap", "effect"),
            ("atmos", "room"),
            ("bed", "music"),
        ]
    }
    d["chapters"][0]["shots"][0].update(
        mode="layers",
        paper="19374F",
        speech={"mode": "voiceover", "text": "A red balloon.", "asset": "voice", "cue_in": 15},
        response={"follow": "sky", "soft": "spark"},
        layers=[
            {
                "asset": "sky",
                "start": {"x": 0.5, "y": 0.5, "width": 1.18},
                "end": {"x": 0.54, "y": 0.52, "width": 1.28},
            },
            {
                "asset": "dot",
                "in": 4,
                "out": 94,
                "opacity": 0.91,
                "clock": "shot",
                "path": [{"frame": 22, "x": 0.3, "y": 0.27, "angle": 6, "width": 0.2}],
                "start": {"x": 0.12, "y": 0.6, "width": 0.1},
                "end": {"x": 0.76, "y": 0.4, "width": 0.24},
                "fade_in": 8,
                "fade_out": 15,
                "ease": "linear",
            },
        ],
    )
    d["effects"] = [
        {"shot": "S001", "asset": "tap", "at": 7, "in": 1, "frames": 4, "gain_db": -9, "fade_in": 1},
        {"shot": "S001", "asset": "tap", "at": 9, "in": 1, "frames": 4, "gain_db": -12, "fade_out": 2},
        {"shot": "S001", "asset": "tap", "at": 84},
    ]
    d["room"] = {"asset": "atmos"}
    d["music"] = {"asset": "bed"}
    d["translations"] = {"fr": {"S001": "Un ballon."}, "zh-Hans": {"S001": "红气球。"}}
    return d


class Limits(unittest.TestCase):
    def test_layers_language_and_effect_contract(self):
        data = example()
        Film(data, Path.cwd())
        for field, value in [
            ("paper", "transparent"),
            ("scene", "sky"),
            ("mode", "text"),
            ("speech", {"mode": "ambience"}),
            ("layers", []),
        ]:
            d = deepcopy(data)
            d["chapters"][0]["shots"][0][field] = value
            with self.assertRaises(StudioError):
                Film(d, Path.cwd())
        for field, value in [
            ("out", 110),
            ("in", 94),
            ("fade_in", 90),
            ("opacity", 2),
            ("asset", "tap"),
        ]:
            d = deepcopy(data)
            d["chapters"][0]["shots"][0]["layers"][1][field] = value
            with self.assertRaises(StudioError):
                Film(d, Path.cwd())
        for item in [{"at": 96}, {"asset": "voice"}, {"shot": "NO"}, {"fade_out": 4}]:
            d = deepcopy(data)
            d["effects"][0].update(item)
            with self.assertRaises(StudioError):
                Film(d, Path.cwd())
        for tracks in [
            {"fr": {}},
            {"zh_Hans": {"S001": "hello"}},
            {"fr": {"S001": "hi"}, "FR": {"S001": "hi"}},
            {"original": {"S001": "test"}},
        ]:
            with self.assertRaises(StudioError):
                Film({**data, "translations": tracks}, Path.cwd())

    def test_feedback_only_updates_existing_caption_fields(self):
        with tempfile.TemporaryDirectory() as place:
            root = Path(place) / "draft"
            f = create(root, draft("Silent.", seconds=2))
            path = Path(place) / "review.json"
            envelope = {
                "format": "h3-review-1",
                "project": f.id,
                "revision": f.revision,
                "backend": "sim",
                "cut": None,
            }
            with Ledger(f) as db:
                for bad in [
                    None,
                    [],
                    [None],
                    [{"shot": "S001", "note": ""}],
                    [{"shot": "S001", "captions": {"original": "new"}}],
                ]:
                    save(path, {**envelope, "items": bad}, replace=True)
                    with self.assertRaises(StudioError):
                        feedback(db, path)
                save(path, {**envelope, "items": [{"shot": "S001", "note": "keep"}]}, replace=True)
                self.assertEqual(notes(db, path)["items"][0]["note"], "keep")
                with self.assertRaises(StudioError):
                    feedback(db, path)


@unittest.skipUnless(HAS_MEDIA, "Needs FFmpeg")
class LayerRender(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "layers"
        self.f = create(self.root, example())
        self.tap = self.root / "assets/tap.wav"
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=seed=252:color=pink:r=48000:a=0.32:d=0.26",
                "-c:a",
                "pcm_s16le",
                self.tap,
            ]
        )

    def media(self):
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=512x288:d=0.1",
                "-frames:v",
                "1",
                "-update",
                "1",
                self.f.root / "assets/sky.png",
            ]
        )
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "nullsrc=s=128x128:d=0.1,format=rgba,geq=r=245:g=82:b=60:a='if(lt(hypot(X-64,Y-64),60),255,0)'",
                "-frames:v",
                "1",
                "-update",
                "1",
                self.root / "assets/dot.png",
            ]
        )
        # Test noise only, including the track used to exercise sidechain ducking.
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "nullsrc=s=512x288:d=0.1,format=rgba,geq=r=245:g=190:b=60:a='if(lt(hypot(X-160,Y-130),35),220,0)'",
                "-frames:v",
                "1",
                "-update",
                "1",
                self.root / "assets/spark.png",
            ]
        )
        for i, key in enumerate(("atmos", "voice", "bed")):
            ff(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    f"anoisesrc=seed={101 + i}:color=pink:r=48000:a=0.11:d=1.7",
                    self.root / f"assets/{key}.wav",
                ]
            )

    def test_effect_signal_and_range(self):
        edl = {"clips": [{"shot": "S001", "start": 0}], "frames": 96}
        post = {}
        self.assertEqual(check_asset(self.tap, "effect")["audio"], "pcm_s16le")
        result = effect_bus(self.f, edl, self.base, post)
        self.assertEqual(post, {"assets/tap.wav": digest(self.tap)})
        self.assertEqual([e["start_sample"] for e in edl["effects"]], [14000, 18000, 168000])
        with wave.open(str(result)) as wav:
            self.assertEqual(wav.getnframes(), 192000)
            self.assertFalse(any(wav.readframes(14000)))
            self.assertTrue(any(wav.readframes(12000)))
            self.assertFalse(any(wav.readframes(142000)))
            self.assertTrue(any(wav.readframes(16000)))
        small = waveform(result, 96, limit=8)
        self.assertEqual(len(small["peaks"]), 8)
        self.assertTrue(small["peaks"][0])
        self.assertFalse(small["peaks"][4])
        self.assertIsNone(effect_bus(self.f, {"clips": [], "frames": 2}, self.base, {}))
        for fail, update in [
            ("EFFECT_RANGE", {"frames": 22}),
            ("EFFECT_RANGE", {"fade_in": 9}),
            ("EFFECT_END", {"at": 94}),
        ]:
            doc = deepcopy(self.f.data)
            doc["effects"] = [{"shot": "S001", "asset": "tap", "at": 0, **update}]
            with self.assertRaises(StudioError) as ctx:
                effect_bus(Film(doc, self.root), edl, self.base, {})
            self.assertEqual(ctx.exception.code, fail)
        effect_bus(Film(doc, self.root), edl | {"chapter": "C01"}, self.base, {})
        ff(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=0.2", self.tap])
        self.assertRaises(StudioError, check_asset, self.tap, "effect")
        ff(["-f", "lavfi", "-i", "anoisesrc=seed=3:r=48000:a=1:d=0.2", self.tap])
        doc["effects"] = [{"shot": "S001", "asset": "tap", "at": 1, "gain_db": 12}]
        with self.assertRaises(StudioError) as ctx:
            effect_bus(Film(doc, self.root), edl, self.base, {})
        self.assertEqual(ctx.exception.code, "EFFECT_CLIP")

    def test_compose_preview_stems_and_feedback(self):
        self.media()

        def call(act, *args):
            return dispatch(parser().parse_args([act, str(self.root), *map(str, args)]))

        for backend in ("loop", "h3"):
            with self.assertRaises(StudioError) as ctx:
                call("plan", "--backend", backend)
            self.assertEqual(ctx.exception.code, "LAYER_BACKEND")
        with self.assertRaises(StudioError):
            call("preview", "--subtitle-lang", "de")
        preview = call("preview", "--sidecar-only", "--stems", "--subtitle-lang", "fr")
        self.assertTrue(preview["ok"], preview["issues"])
        self.assertTrue(probe(Path(preview["video"]))["simulation"])
        report = call("health", "--backend", "local", "--deep")
        self.assertEqual(report["actions"][0]["action"], "compose")
        self.assertEqual(report["layers"], 1)
        self.assertEqual(report["effects"], 3)
        self.assertFalse(call("health", "--backend", "h3")["ok"])
        self.assertTrue(call("compose")["rendered"][0]["selected"])
        self.assertEqual(call("compose")["rendered"], [])
        result = call("edit", "--backend", "local", "--sidecar-only", "--stems", "--subtitle-lang", "fr")
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["state"], "REVIEW")
        self.assertIn("assets/spark.png", result["post_inputs"])
        expressive = read_json(self.root / result["folder"] / "timeline.json")["clips"][0]["response"]
        self.assertEqual(expressive["source"], "voice_rms")
        self.assertGreaterEqual(expressive["states"][0]["intervals"][0][0], 15)
        self.assertEqual(result["qc"]["media"]["width"], 1344)
        self.assertEqual(set(result["stems"]), {"room", "original", "dialogue", "effects", "music"})
        self.assertEqual({s["samples"] for s in result["qc"]["stems"].values()}, {192000})
        self.assertEqual(len(result["qc"]["waveform"]["peaks"]), 48)
        self.assertTrue(
            call(
                "edit",
                "--backend",
                "local",
                "--reuse",
                "--sidecar-only",
                "--stems",
                "--subtitle-lang",
                "fr",
            )["reused_export"]
        )
        folder = self.root / result["folder"]
        self.assertEqual(
            (folder / "captions.srt").read_bytes(), (folder / "captions.fr.srt").read_bytes()
        )
        self.assertTrue(
            (folder / "captions.vtt").read_text("utf-8").startswith("WEBVTT\n\n00:00:00.625 -->")
        )
        self.assertIn("红气球", (folder / "captions.zh-Hans.vtt").read_text("utf-8"))
        self.assertIn("A red balloon.", (folder / "captions.original.srt").read_text("utf-8"))
        post = self.base / "post.zip"
        extra = ["--otio"] if importlib.util.find_spec("opentimelineio") is not None else []
        pack = call("handoff", result["id"], post, *extra)
        self.assertEqual(pack["sha256"], digest(post))
        self.assertFalse(pack["sent"])
        self.assertFalse(pack["includes_raw"])
        self.assertFalse(pack["simulation"])
        with zipfile.ZipFile(post) as z:
            self.assertIn("captions.zh-Hans.srt", z.namelist())
            self.assertIn("stem-effects.flac", z.namelist())
            self.assertIn("reference.m4a", z.namelist())
            self.assertEqual("timeline.otio" in z.namelist(), bool(extra))
            self.assertFalse(any("/" in n for n in z.namelist()))
            self.assertNotIn("tap.wav", z.read("handoff.json").decode("utf-8"))
            self.assertNotIn("takes/", z.read("handoff.json").decode("utf-8"))
            self.assertIn(b"S001,0,96,24", z.read("cuts.csv"))
            self.assertFalse(probe(Path(z.extract("picture.mp4", self.base)))["audio"])
        with self.assertRaises(StudioError):
            call("handoff", result["id"], self.root / "bad.zip")
        archive = self.base / "screen.zip"
        with Ledger(self.f) as db:
            screening(db, "local", archive)
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(set(z.namelist()), {"film.mp4", "captions.srt", "index.html"})
            html = z.read("index.html").decode("utf-8")
            self.assertIn("Un ballon.", html)
            self.assertIn('"waveform"', html)
            self.assertNotIn("A red balloon.", html)
            self.assertNotIn("红气球。", html)
            self.assertNotIn("tap.wav", html)
        ticket = self.base / "review.json"
        item = {
            "shot": "S001",
            "take": result["takes"]["S001"],
            "note": "Keep the picture.",
            "captions": {"fr": "Le ballon.", "original": "Balloon."},
        }
        envelope = {
            "format": "h3-review-1",
            "project": self.f.id,
            "revision": self.f.revision,
            "cut": result["id"],
            "backend": "local",
            "items": [item],
        }
        save(ticket, envelope)
        preview = call("feedback", ticket)
        self.assertEqual(len(preview["changes"]), 2)
        self.assertEqual(Film.load(self.root).revision, self.f.revision)
        item["note"] = "Another cut."
        save(ticket, envelope, replace=True)
        with self.assertRaises(StudioError):
            call("feedback", ticket, "--apply", preview["digest"])
        request = call("feedback", ticket)
        applied = call("feedback", ticket, "--apply", request["digest"])
        self.assertEqual(applied["camera_changes"], [])
        self.assertEqual(applied["downstream"], [])
        self.assertEqual(applied["state"], "APPLIED")
        self.assertEqual(Film.load(self.root).shots["S001"]["speech"]["text"], "A red balloon.")
        with self.assertRaises(StudioError):
            call("feedback", ticket)
        current = Film.load(self.root)
        with Ledger(current) as db:
            self.assertEqual(Planner(db, "sim").plan()["jobs"], [])
            self.assertEqual(Planner(db, "local").plan()["jobs"], [])
            updated = edit(db, "local", burn=False, reuse=True)
            self.assertFalse(updated["reused_export"])
            self.assertEqual(updated["cache"]["reused_shots"], 1)
            self.assertFalse(updated["stems"])
            from h3studio.handoff import handoff

            with self.assertRaises(StudioError) as ctx:
                handoff(db, updated["id"], self.base / "missing.zip")
            self.assertEqual(ctx.exception.code, "NEED_CLEAN")
            self.assertIn(
                "Balloon.", (self.root / updated["folder"] / "captions.srt").read_text("utf-8")
            )
            self.assertTrue(db.post_current(updated))
            self.tap.write_bytes(b"corrupt")
            self.assertFalse(db.post_current(updated))
            (folder / "stem-effects.flac").write_bytes(b"bad")
            self.assertRaises(StudioError, verify_cut, db, result["id"])
