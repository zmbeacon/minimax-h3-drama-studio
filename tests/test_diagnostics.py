"""Known anomalies, expected scene changes and false-positive control."""

import tempfile
import unittest
from pathlib import Path

from h3studio.diagnostics import parse_picture, scan_native, scan_picture
from h3studio.draft import create, draft
from h3studio.edit import edit
from h3studio.engine import ingest
from h3studio.ledger import Ledger
from h3studio.media import ff
from tests.test_media import HAS_MEDIA


def clip(shot, start, end, fade=0):
    return {"shot": shot, "start": start, "end": end, "overlap": 0, "fade_out": fade, "in": 0}


class RuleTests(unittest.TestCase):
    def test_expected_transitions_and_tail_freeze(self):
        edl = {"clips": [clip("A", 0, 48), clip("B", 48, 120, 18)], "frames": 120}
        log = (
            "lavfi.scd.score: 21.6, lavfi.scd.time: 2\n"
            "lavfi.scd.score: 20.7, lavfi.scd.time: 2.5\n"
            "lavfi.freezedetect.freeze_start: 3.2\n"
            "black_start:4.3 black_end:5 black_duration:0.7"
        )
        result = parse_picture(log, edl)
        self.assertEqual([x["kind"] for x in result["events"]], ["cut", "freeze"])
        self.assertEqual(result["events"][0]["frame"], 60)
        self.assertEqual(result["events"][1]["end"], 120)
        self.assertEqual(result["events"][1]["shot"], "B")
        self.assertFalse(result["issues"])


@unittest.skipUnless(HAS_MEDIA, "Needs FFmpeg")
class SignalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.p = self.base / "signal.mp4"

    def test_fault_positions_and_native_window(self):
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=256x144:r=24:d=1[a];color=red:s=256x144:r=24:d=2[b];color=black:s=256x144:r=24:d=1[c];testsrc2=s=256x144:r=24:d=2[d];[a][b][c][d]concat=n=4:v=1:a=0",
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=color=pink:d=6:r=48000:a=0.25,volume='if(between(t,1.5,4.5),0,1)':eval=frame",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                self.p,
            ]
        )
        c = clip("A", 0, 144)
        c.update(path=self.p.name, line={"start": 48, "end": 72, "mode": "native", "timing": "manual"})
        timeline = {"frames": 144, "size": [256, 144], "backend": "local", "clips": [c]}
        events = scan_picture(self.p, timeline)["events"]
        self.assertIn(("black", 72, 96), [(e["kind"], e["frame"], e["end"]) for e in events])
        self.assertIn(("freeze", 24, 72), [(e["kind"], e["frame"], e["end"]) for e in events])
        self.assertEqual(scan_native(self.base, timeline)[1], ["SILENT_VOICE_WINDOW_A"])
        c["line"].update(start=0, end=24)
        self.assertTrue(scan_native(self.base, timeline)[0][0]["detected_energy"])
        self.assertEqual(scan_native(self.base, {**timeline, "backend": "sim"}), ([], []))
        d = draft("A voice.", seconds=6)
        d["assets"]["actor"] = {"kind": "actor", "file": "assets/a.png", "name": "A", "rights": "test"}
        d["chapters"][0]["shots"][0].update(
            mode="reference",
            positions={"actor": {"zone": "right", "facing": "left"}},
            speech={
                "mode": "native",
                "actor": "actor",
                "text": "Test",
                "language": "English",
                "cue_in": 48,
                "cue_out": 72,
            },
        )
        f = create(self.base / "set", d)
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "color=red:s=128x128",
                "-frames:v",
                "1",
                "-update",
                "1",
                f.root / "assets/a.png",
            ]
        )
        with Ledger(f) as db:
            ingest(db, "S001", self.p)
            result = edit(db, "local", burn=False)
            self.assertEqual(result["state"], "HOLD")
            self.assertIn("SILENT_VOICE_WINDOW_S001", result["issues"])

    def test_solid_black_hidden_under_subtitles(self):
        ff(["-f", "lavfi", "-i", "color=black:s=320x180:r=24:d=2", "-c:v", "libx264", self.p])
        d = draft("Black.", seconds=2)
        d["chapters"][0]["shots"][0].update(speech={"mode": "mute"}, caption="Draft")
        f = create(self.base / "set", d)
        with Ledger(f) as db:
            ingest(db, "S001", self.p)
            result = edit(db, "local")
            self.assertEqual(result["technical"], "FAIL")
            self.assertIn("BLACK_PICTURE", result["issues"])
