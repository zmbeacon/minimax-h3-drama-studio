"""The illustration can be regenerated entirely from the installed package."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from h3studio.cli import dispatch, parser
from h3studio.film import Film
from h3studio.kite import create_kite, example
from h3studio.layers import _render
from h3studio.media import probe
from h3studio.performance import ranges
from h3studio.util import StudioError
from tests.test_media import HAS_MEDIA


class Performance(unittest.TestCase):
    def test_optional_components_fail_before_creating_example(self):
        import sys

        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "unstarted"

            def test(flags, code):
                with self.assertRaises(StudioError) as error:
                    dispatch(parser().parse_args(["preview", str(dest), "--kite", *flags]))
                self.assertEqual(error.exception.code, code)
                self.assertFalse(dest.exists())

            test(["--subtitle-lang", "de"], "LANGUAGE")
            test(["--cache-mib", "-2"], "CACHE_BUDGET")
            with patch.dict(sys.modules, {"opentimelineio": None}):
                test(["--otio"], "OTIO")
            with patch("h3studio.cli.capabilities", return_value={"ok": False, "missing": ["flac"]}):
                test(["--stems"], "TOOL_MISSING")

    def test_measured_levels_hold_on_syllable_gaps(self):
        self.assertEqual(
            ranges([-41, -19, -17, -39, -24, -19, -30, -60], 3, 20, -36, True),
            {"soft": [[6, 10]], "strong": [[4, 6]]},
        )
        self.assertEqual(
            ranges([-12, -25, -22, -20, -16], -1, 3, -30, False), {"soft": [[0, 3]], "strong": []}
        )
        self.assertEqual(ranges([-42] * 10, 1, 20, -36, True), {"soft": [], "strong": []})

    def test_preset_and_animation_rules(self):
        d = example()
        f = Film(d, Path.cwd())
        self.assertEqual((f.frames, len(f.shots), len(f.assets)), (684, 5, 25))
        self.assertEqual(len(f.data["effects"]), 10)
        self.assertEqual(f.canvas(True), (1280, 720))
        self.assertEqual(Film(example("1080p"), Path.cwd()).canvas(), (1920, 1080))
        for updates in [
            {"trim": 1},
            {"speed": 1.1},
            {"response": {"follow": "missing", "soft": "aheSoft"}},
            {"response": {"follow": "ahe", "soft": "tap"}},
        ]:
            bad = deepcopy(d)
            bad["chapters"][0]["shots"][1].update(updates)
            with self.assertRaises(StudioError):
                Film(bad, Path.cwd())
        swapped = deepcopy(d)
        alternate = swapped["chapters"][0]["shots"][1]
        alternate["response"]["strong"] = "aheSoft"
        self.assertEqual(Film(swapped, Path.cwd()).compiled("S0002"), f.compiled("S0002"))
        alternate["layers"][3]["opacity"] = 0.5
        with self.assertRaises(StudioError):
            Film(swapped, Path.cwd())
        for tick in (0, 55, 143, 144):
            data = example()
            data["chapters"][0]["shots"][0]["layers"][2]["path"][0]["frame"] = tick
            with self.assertRaises(StudioError):
                Film(data, Path.cwd())

    def test_windows_long_argv_and_legacy_filter_option(self):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "output.mp4"
            with patch(
                "h3studio.layers.ff", side_effect=[StudioError("PROCESS", "Unrecognized option"), "ok"]
            ) as mock:
                self.assertEqual(_render([], "a" * 20000, [target], 300), "ok")
                self.assertEqual(mock.call_args_list[0].args[0][0], "-/filter_complex")
                self.assertEqual(mock.call_args_list[1].args[0][0], "-filter_complex_script")
            with patch("h3studio.layers.ff", side_effect=StudioError("PROCESS", "bad media")) as mock:
                self.assertRaises(StudioError, _render, [], "a" * 20000, [target], 300)
                self.assertEqual(mock.call_count, 1)
            self.assertEqual(list(Path(work).iterdir()), [])


@unittest.skipUnless(HAS_MEDIA, "Needs FFmpeg")
class KiteProject(unittest.TestCase):
    def test_offline_project_from_cli(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work) / "New project"
            with (
                patch("h3studio.kite.available_font", return_value=None),
                patch("h3studio.cli._progress"),
            ):
                doc = dispatch(parser().parse_args(["new", str(dest), "--kite"]))
            self.assertEqual(doc["gpu_seconds"], 0)
            film = Film.load(dest)
            self.assertEqual(len(film.inventory()), 25)
            self.assertEqual(probe(film.media("sky"))["width"], 1280)
            self.assertEqual(probe(film.media("aheSoft"))["width"], 560)
            self.assertEqual(probe(film.media("air"))["hz"], 48000)
            self.assertRaises(StudioError, create_kite, dest)
            self.assertRaises(
                StudioError,
                dispatch,
                parser().parse_args(["preview", str(dest), "--resolution", "1080p"]),
            )

    def test_very_long_filter_file(self):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "output.mp4"
            _render(
                ["-f", "lavfi", "-i", "color=s=32x32:d=1:r=24"],
                "[0:v]null[out]" + " " * 19000,
                ["-map", "[out]", "-c:v", "libx264", target],
                timeout=60,
            )
            self.assertEqual(probe(target, count=True)["frames"], 24)
