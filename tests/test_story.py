import copy
import tempfile
import unittest
from pathlib import Path

from h3studio.draft import create, demo, draft, storyboard
from h3studio.film import Film, frames_to_time, raw_frames
from h3studio.util import StudioError, canonical, inside, loads, save


class StoryTests(unittest.TestCase):
    def setUp(self):
        self.data = demo()
        self.shots = [s for c in self.data["chapters"] for s in c["shots"]]
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "电影 '夜'[3]"

    def bad(self, code):
        with self.assertRaises(StudioError) as r:
            Film(self.data, self.path)
        self.assertEqual(r.exception.code, code, str(r.exception))

    def test_timing_and_chapters(self):
        f = create(self.path, self.data)
        self.assertEqual(f.frames, 24 * 24)
        self.assertEqual(f.revision, Film.load(self.path).revision)
        self.assertIn("S06", storyboard(f))
        self.assertEqual(f.affected({"S04"}), ["S05"])
        self.assertEqual(f.compiled("S05")["tail_index"], 85)
        self.assertEqual(f.scope("C02"), ["S04", "S05", "S06"])
        with self.assertRaises(StudioError):
            create(self.path, self.data)

    def test_graph_of_designs(self):
        self.data["assets"]["lin"]["references"] = ["shan"]
        f = Film(self.data, self.path)
        self.assertLess(f.generated.index("shan"), f.generated.index("lin"))
        self.data["assets"]["shan"]["references"] = ["lin"]
        self.bad("ASSET_CYCLE")

    def test_directed_actions_reach_the_compiled_camera(self):
        self.data["assets"]["lamp"] = {"kind": "prop", "name": "brass lamp", "design": "a small light"}
        s = self.shots[3]
        before = Film(self.data, self.path).compiled("S04")
        end = copy.deepcopy(s["positions"]["lin"])
        end.update(holding=["lamp"], action="Raises the handle", look="wet sleeves")
        s.update(end={"lin": end}, bridge="Camera crosses behind the console")
        after = Film(self.data, self.path).compiled("S04")
        self.assertNotEqual(before, after)
        for detail in ("brass lamp", "Raises the handle", "wet sleeves", "Camera crosses"):
            self.assertIn(detail, after["text"])

    def test_named_model_voice_required_before_any_render(self):
        voice = self.shots[-1]["speech"]
        voice["source"] = "qwen"
        self.bad("VOICE")
        voice["voice_name"] = "CustomVoice-A"
        Film(self.data, self.path)

    def test_every_story_length(self):
        for length in [1, 5, 60, 120, 300, 3600, 7200]:
            f = Film(draft("海风拂过码头。少女停下脚步。", seconds=length), self.path)
            self.assertEqual(f.frames, 24 * length)
            self.assertTrue(all(raw_frames(s) >= s["frames"] for s in f.shots.values()))

    def test_grid_handles(self):
        for count in range(6, 421):
            for speed in (0.75, 1, 1.125, 1.35):
                n = raw_frames({"frames": count, "speed": speed, "trim": 7})
                self.assertEqual(n % 17, 5)
                self.assertTrue(n - 17 < count * speed + 7 <= n + 1e-6)

    def test_srt_rollover(self):
        self.assertEqual(frames_to_time(86400), "01:00:00,000")
        self.assertEqual(frames_to_time(1439), "00:00:59,958")

    def test_story_continuity(self):
        self.shots[2]["positions"] = copy.deepcopy(self.shots[2]["positions"])
        self.shots[2]["positions"]["lin"]["zone"] = "doorway outside"
        self.shots[2]["visual"] = "A doorway. The woman is perfectly still."
        self.bad("CONTINUITY")
        self.shots[2]["bridge"] = "We show her step outside."
        self.shots[3]["bridge"] = "Cut back to the booth."
        Film(self.data, self.path)
        self.shots[3].pop("bridge")
        self.shots[3]["axis"] = "B"
        self.bad("AXIS")

    def test_speech_braces(self):
        f = Film(self.data, self.path)
        p = f.compiled("S03")["text"]
        self.assertIn("<Subject 2> (S1)", p)
        self.assertIn("<d>[Chinese]", p)
        self.assertEqual(len(p.split("\n\n")), 6)
        self.assertNotIn("voiceover", f.compiled("S06")["text"])
        self.shots[1]["visual"] = "<Picture 1 bad"
        self.bad("RAW_TAG")

    def test_voice_binding(self):
        self.data["assets"]["a"] = {
            "kind": "voice",
            "name": "单声",
            "file": "assets/a.wav",
            "rights": "own recording",
        }
        self.data["assets"]["shan"]["voice"] = "a"
        f = Film(self.data, self.path)
        self.assertIn("<Audio 1> is the voice timbre for <Subject 2> (S1)", f.compiled("S03")["text"])
        self.assertTrue(f.compiled("S03")["voice_ref"])
        self.assertFalse(f.compiled("S02")["voice_ref"])
        with self.assertRaises(StudioError):
            f.inventory()

    def test_contract_cases(self):
        original = self.shots[0].copy()
        for k, val, code in [
            ("id", "s02", "DUPLICATE_ID"),
            ("id", "con", "BAD_ID"),
            ("frames", -1, "RANGE"),
            ("frames", True, "TYPE"),
            ("quality", "8", "OPTION"),
            ("xx", 1, "UNKNOWN_FIELD"),
            ("mode", "typo", "OPTION"),
            ("mode", "continue", "CONTINUE"),
            ("scene", "none", "BAD_REF"),
            ("speed", 1.5, "RANGE"),
            ("speech", {"mode": "native"}, "DIALOGUE"),
            ("speech", {"mode": "mute", "text": "no"}, "DIALOGUE"),
            ("overlap", 110, "TRANSITION"),
        ]:
            with self.subTest(key=k):
                self.shots[0].clear()
                self.shots[0].update(original)
                self.shots[0][k] = val
                self.bad(code)
        self.data["chapters"] = []
        self.bad("COUNT")

    def test_boundaries(self):
        for path in (
            "../out",
            "C:/temp",
            "files\\here",
            "public/.",
            "/etc/a",
            "aux.txt",
            "dir/ab:c",
            "test.",
        ):
            with self.assertRaises(StudioError):
                inside(self.path, path)
        with self.assertRaises(StudioError):
            loads('{"x":1,"x":2}')
        with self.assertRaises(StudioError):
            loads('{"x":NaN}')
        self.assertEqual(canonical({"y": 2, "x": 1}), canonical({"x": 1, "y": 2}))
        save(self.path / "hello.json", {})
        with self.assertRaises(StudioError):
            save(self.path / "hello.json", {})
        save(self.path / "hello.json", {"revision": 2}, replace=True)

    def test_last_frame_only(self):
        s = self.shots[0]
        s.update(mode="keyframes", last="port")
        f = Film(self.data, self.path)
        self.assertIn("final frame, <Picture 1>", f.compiled("S01")["text"])
