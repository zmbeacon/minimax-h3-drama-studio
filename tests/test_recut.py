"""Round trips use synthetic cuts at 30 fps and a nonintegral manual boundary."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from h3studio.cli import dispatch, parser
from h3studio.edit import edit
from h3studio.film import Film
from h3studio.health import health
from h3studio.ledger import Ledger
from h3studio.media import PROXY_TAG, ff, probe
from h3studio.plan import Planner
from h3studio.project import restore, revise, snapshot
from h3studio.recut import analyze, import_video, select_boundaries, source_story
from h3studio.util import StudioError, digest, read_json, save
from tests.test_media import HAS_MEDIA


class Rules(unittest.TestCase):
    def test_merge_by_strength_and_frame_limits(self):
        self.assertEqual(
            select_boundaries(
                [(1, 99), (19, 18), (12, 13), (22, 15), (19, 18), (92, 19), (105, 16)], 100, 10
            ),
            [0, 19, 100],
        )
        self.assertEqual(select_boundaries([], 1441), [0, 720, 1441])
        self.assertEqual(select_boundaries([], 3600, manual=[1439]), [0, 1439, 2519, 3600])
        for bad in ([5], [90, 80], [20, 20], [20, 95], [100], [6.0], [True]):
            with self.subTest(bad=bad), self.assertRaises(StudioError):
                select_boundaries([], 100, manual=bad)
        with self.assertRaises(StudioError):
            select_boundaries([], 100, 3)
        with self.assertRaises(StudioError):
            source_story({}, " ", "")
        with self.assertRaises(StudioError):
            analyze(Path("somefile.png"))
        with self.assertRaises(StudioError):
            analyze(Path("test.mp4"), threshold=float("nan"))

    def test_chapter_intervals_keep_provenance(self):
        info = {
            "frames": 600,
            "sha256": "f" * 64,
            "approval": "a" * 64,
            "width": 256,
            "height": 420,
            "segments": [
                {"id": f"S{i:04}", "start": 24 * i, "frames": 24, "audio": "mute", "timecode": "local"}
                for i in range(25)
            ],
        }
        data = source_story(info, "synthetic", "Test")
        f = Film(data, Path.cwd())
        self.assertEqual(len(f.chapters), 2)
        self.assertEqual(f.frames, 600)
        self.assertEqual(data["aspect"], "portrait")
        data["chapters"][0]["shots"][0]["trim"] = 1
        with self.assertRaises(StudioError):
            Film(data, Path.cwd())


@unittest.skipUnless(HAS_MEDIA, "Needs FFmpeg")
class Recut(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.path = self.base / "三段 特效.mp4"
        self.root = self.base / "movie"

    def test_scan_new_import_trim_hash_proof_restore(self):
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "color=blue:s=320x240:r=30:d=2[a];color=white:s=320x240:r=30:d=2[b];testsrc2=s=320x240:d=3:r=30[c];[a][b][c]concat=n=3:v=1:a=0",
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=d=7:r=48000:a=.1:seed=815,volume='if(between(t,2,4),0,1)':eval=frame",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                self.path,
            ]
        )
        old = digest(self.path)
        scan = analyze(self.path)
        self.assertEqual(scan["cuts"], [48, 96])
        self.assertEqual(scan["frames"], 168)
        self.assertEqual(scan["input_fps"], 30)
        self.assertEqual([s["audio"] for s in scan["segments"]], ["ambience", "mute", "ambience"])
        self.assertLessEqual(abs(scan["silence"][0][0] - 48), 1)
        self.assertRaises(
            StudioError,
            import_video,
            self.root,
            self.path,
            rights="test",
            manual=[50],
            approval=scan["approval"],
        )
        self.assertFalse(self.root.exists())
        progress = []
        result = import_video(
            self.root,
            self.path,
            rights="synthetic",
            approval=scan["approval"],
            progress=lambda *args: progress.append(args),
        )
        self.assertTrue(progress)
        self.assertEqual(result["muted"], ["S0002"])
        self.assertEqual(digest(self.path), old)
        self.assertRaises(StudioError, import_video, self.root, self.path, rights="test")
        f = Film.load(self.root)
        with Ledger(f) as db:
            plan = Planner(db, "local").plan()
            self.assertEqual(plan["jobs"], [])
            self.assertEqual(health(db, "sim")["issues"][0]["code"], "LOCAL_MEDIA")
            self.assertEqual(health(db, "local")["archive_shots"], 3)
            spoofed = deepcopy(f.data)
            spoofed["chapters"][0]["shots"][1]["source_in"] -= 1
            with self.assertRaises(StudioError):
                revise(db, spoofed, f.revision)
            for backend in ("h3", "loop", "sim"):
                with self.assertRaises(StudioError) as err:
                    Planner(db, backend).plan()
                self.assertEqual(err.exception.code, "SOURCE_BACKEND")
            revision = deepcopy(f.data)
            s = revision["chapters"][0]["shots"][2]
            s.update(trim=7, frames=60)
            revise(db, revision, f.revision)
        with Ledger(Film.load(self.root)) as db:
            self.assertEqual(Planner(db, "local").plan()["jobs"], [])
            cut = edit(db, "local", burn=False, stems=True)
            self.assertTrue(cut["ok"], cut["issues"])
            self.assertEqual(cut["frames"], 156)
            self.assertEqual(cut["qc"]["stems"]["original"]["samples"], 312000)
            self.assertEqual(cut["qc"]["waveform"]["peaks"][36], 0)
            timeline = read_json(self.root / cut["folder"] / "timeline.json")
            self.assertEqual(
                timeline["clips"][-1]["origin"], {"sha256": old, "in": 103, "out_exclusive": 163}
            )
            archive = self.base / "project.zip"
            snap = snapshot(db, archive)
            file = self.root / "source-map.json"
            save(file, {**read_json(file), "cuts": []}, replace=True)
            self.assertFalse(health(db, "local")["ok"])
            with self.assertRaises(StudioError):
                snapshot(db, self.base / "damaged.zip")
            file.unlink()
            with self.assertRaises(StudioError):
                snapshot(db, self.base / "missing.zip")
        dest = self.base / "copy"
        restore(archive, snap["sha256"], dest)
        self.assertEqual(read_json(dest / "source-map.json"), scan)
        self.assertEqual(digest(self.path), old)

    def test_manual_frame_precision_no_audio_and_marked_source(self):
        ff(["-f", "lavfi", "-i", "testsrc2=s=160x128:d=3:r=24", "-an", "-c:v", "libx264", self.path])
        cli = parser()
        no_cuts = dispatch(cli.parse_args(["scan", str(self.path), "--cuts", "none"]))
        self.assertEqual(no_cuts["source"], "manual")
        self.assertFalse(no_cuts["cuts"])
        self.assertEqual(no_cuts["silence"], [[0, 72]])
        result = dispatch(
            cli.parse_args(
                [
                    "import-video",
                    str(self.root),
                    str(self.path),
                    "--cuts",
                    "29,40",
                    "--rights",
                    "original test generator",
                ]
            )
        )
        self.assertEqual(result["cuts"], [29, 40])
        with Ledger(Film.load(self.root)) as db:
            frames = [
                probe(db.verified_path(db.task(db.heads("local")[k])), count=True)["frames"]
                for k in db.film.shots
            ]
            self.assertEqual(frames, [29, 11, 32])
        marked = self.base / "marked.mp4"
        ff(["-i", self.path, "-c", "copy", *PROXY_TAG, marked])
        with self.assertRaises(StudioError) as err:
            analyze(marked)
        self.assertEqual(err.exception.code, "SIM_SOURCE")

    def test_phone_rotation_and_non_square_pixels(self):
        from h3studio.media import command
        from h3studio.recut import _normalize, display_size

        self.assertEqual(
            display_size({"width": 400, "height": 160, "rotation": -90, "sar": "N/A"}), (160, 400)
        )
        self.assertEqual(
            display_size({"width": 320, "height": 160, "rotation": 90, "sar": "5:4"}), (160, 400)
        )
        self.assertEqual(
            display_size({"width": 160, "height": 320, "rotation": 0, "sar": "4:5"}), (160, 400)
        )
        if "-display_rotation" not in command(["ffmpeg", "-hide_banner", "-h", "full"])[0]:
            self.skipTest("Local FFmpeg does not support the display_rotation input option")
        src = self.base / "rotated.mp4"
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x160:r=30:d=2,setsar=5/4",
                "-an",
                "-c:v",
                "libx264",
                self.path,
            ]
        )
        ff(["-display_rotation:v:0", "90", "-i", self.path, "-c", "copy", src])
        doc = analyze(src)
        self.assertEqual((doc["width"], doc["height"]), (160, 400))
        self.assertEqual(source_story(doc, "test", "Rotated")["aspect"], "portrait")
        out = self.base / "portrait.mkv"
        _normalize(src, doc, out)
        got = probe(out, count=True)
        self.assertEqual(
            (got["width"], got["height"], got["sar"], got["rotation"], got["frames"]),
            (160, 400, "1:1", 0, 48),
        )

    def test_offset_and_short_audio_missing_duration(self):
        from h3studio.media import waveform
        from h3studio.recut import _normalize

        src = self.base / "late.mkv"
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=200x156:r=30:d=3",
                "-itsoffset",
                "0.5",
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=d=2:r=48000:a=.1:seed=22",
                "-c:v",
                "libx264",
                "-c:a",
                "pcm_s16le",
                src,
            ]
        )
        doc = analyze(src, manual=[12, 60])
        self.assertAlmostEqual(doc["audio_offset"], 0.5)
        self.assertEqual(doc["silence"], [[0, 12], [60, 72]])
        self.assertEqual([e["audio"] for e in doc["segments"]], ["mute", "ambience", "mute"])
        dest = self.base / "clock.mkv"
        _normalize(src, doc, dest)
        peaks = waveform(dest, 72)["peaks"]
        self.assertFalse(any(peaks[:6]))
        self.assertTrue(all(peaks[6:-6]))
        self.assertFalse(any(peaks[-6:]))
