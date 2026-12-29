"""Real, short CPU/FFmpeg boundaries. No speech services, external files, music or GPU."""

import math
import shutil
import tempfile
import unittest
from pathlib import Path

from h3studio.draft import create, draft
from h3studio.edit import REVIEW, deliver, edit
from h3studio.engine import ingest, local_run
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.media import (
    audio_test,
    capabilities,
    check_master,
    ff,
    frame,
    meter,
    parse_meter,
    probe,
    sheet,
    verdict,
)
from h3studio.plan import Planner
from h3studio.speech import prepare_voice, verify_words, voice_bus
from h3studio.util import StudioError, digest, read_json, save

HAS_MEDIA = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def fixture(path, d=2.0, kind="noise", audio=None):
    args = ["-f", "lavfi", "-i", f"testsrc2=size=256x144:rate=24:duration={d}"]
    if kind != "none":
        source = (
            "anullsrc=cl=stereo:r=48000"
            if kind == "silent"
            else "anoisesrc=color=pink:r=48000:a=0.24:seed=99"
        )
        args.extend(
            ["-f", "lavfi", "-i", source + f":d={audio or d}", "-ar", "48000", "-ac", "2", "-c:a", "aac"]
        )
    ff([*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", path])


def wav(path, d=1.2, silence=False):
    # Fixed broadband test stimulus only. Never synthesize or fetch music in a test.
    pattern = "anullsrc=r=48000" if silence else "anoisesrc=r=48000:seed=21:color=white:amplitude=0.14"
    ff(["-f", "lavfi", "-i", f"{pattern}:d={d}", "-ac", "2", path])


class LogicTests(unittest.TestCase):
    def test_unknown_is_not_pass(self):
        self.assertEqual(verdict(audio_test(parse_meter("I: -12.0 LUFS Peak: -2.0 dBFS"))), "UNKNOWN")
        self.assertEqual(verdict(audio_test({"lufs": -20, "peak": None})), "UNKNOWN")
        self.assertEqual(verdict(audio_test({"lufs": -70, "peak": None})), "FAIL")
        self.assertEqual(verdict(audio_test({"lufs": -14, "peak": 0.5}, maximum=-0.5)), "FAIL")

    def test_recognized_word_boundaries(self):
        data = {"text": "我来了。", "words": [{"text": "我来了", "start": 1, "end": 2}], "sha256": "x"}
        self.assertEqual(verify_words(data, "我来了", "x", {"frames": 48, "trim": 5}), (19, 43))
        for other in [
            dict(data, sha256="y"),
            dict(data, text="我来"),
            dict(data, words=[]),
            dict(data, words=[{"start": 0, "end": 4}]),
        ]:
            with self.assertRaises(StudioError):
                verify_words(other, "我来了", "x", {"frames": 48})


@unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg and ffprobe required")
class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.root = self.dir / "测试 'edit' [v2]"
        self.src = self.dir / "src中文.mp4"

    def test_capability(self):
        self.assertTrue(capabilities("plan")["ok"])
        self.assertTrue(capabilities("simulate")["ok"])

    def test_video_without_sound_explicit_mute_only(self):
        data = draft("Before dawn", seconds=2)
        data["chapters"][0]["shots"][0]["speech"] = {"mode": "mute"}
        f = create(self.root, data)
        fixture(self.src, d=2.0, kind="none")
        with Ledger(f) as db:
            ingest(db, "S001", self.src)
            cut = edit(db, "local")
            self.assertEqual(cut["technical"], "PASS")
            self.assertEqual(cut["qc"]["media"]["frames"], 48)
            self.assertEqual(cut["qc"]["media"]["channels"], 2)

    def test_decoded_frame_clock_matches_continuation(self):
        """The intensity of each input frame encodes its frame number, even after compression."""
        import re

        from h3studio.edit import _segment
        from h3studio.film import source_end, source_index

        ff(
            [
                "-f",
                "lavfi",
                "-i",
                "nullsrc=s=128x72:r=24:d=1.75,geq=lum=16+N*5:cb=128:cr=128",
                "-c:v",
                "libx264",
                "-crf",
                "0",
                self.src,
            ]
        )
        for speed in (0.75, 0.85, 1, 1.1, 1.15, 1.25, 1.35, 1.24999999999999, 0.99999999999999):
            with self.subTest(speed=speed):
                shot = {"speed": speed, "frames": 24, "trim": 3}
                entry = {
                    **shot,
                    "shot": "A",
                    "line": {"mode": "mute"},
                    "in": 3,
                    "out_exclusive": source_end(shot),
                    "fade_out": 0,
                    "transition": "cut",
                    "overlap": 0,
                }
                (dest, *_), _ = _segment(self.src, entry, (128, 72), self.dir, False, {})
                log = ff(
                    [
                        "-i",
                        dest,
                        "-vf",
                        "signalstats,metadata=print:key=lavfi.signalstats.YAVG",
                        "-an",
                        "-f",
                        "null",
                        "-",
                    ],
                    level="info",
                )
                samples = [round((float(n) - 16) / 5) for n in re.findall(r"YAVG=([\d.]+)", log)]
                self.assertEqual(samples, [source_index(shot, i) for i in range(24)])

    def test_final_black_frame_really_black(self):
        import re

        from h3studio.edit import _segment

        fixture(self.src)
        entry = dict(
            shot="last",
            line={"mode": "mute"},
            out_exclusive=48,
            frames=48,
            speed=1,
            fade_out=12,
            transition="cut",
            overlap=0,
        )
        entry["in"] = 0
        (dest, *_), _ = _segment(self.src, entry, (256, 144), self.dir, False, {})
        log = ff(
            [
                "-i",
                dest,
                "-vf",
                "signalstats,metadata=print:key=lavfi.signalstats.YAVG",
                "-an",
                "-f",
                "null",
                "-",
            ],
            level="info",
        )
        averages = [float(n) for n in re.findall(r"YAVG=([\d.]+)", log)]
        self.assertEqual(len(averages), 48)
        self.assertGreater(averages[-13], 60)
        self.assertLessEqual(averages[-1], 17)

    def test_real_silent_measurement(self):
        fixture(self.src, kind="silent")
        stats = meter(self.src)
        self.assertIsNone(stats["peak"])
        self.assertIn("SILENCE", audio_test(stats))
        qc = check_master(self.src, 48, [], [])
        self.assertEqual(qc["verdict"], "FAIL")
        self.assertIn("UNKNOWN_SHOT_LEVELS", qc["issues"])

    def test_missing_or_no_audio_keeps_old(self):
        fixture(self.src)
        f = create(self.root, draft("The clock ticks.", seconds=1))
        with Ledger(f) as db:
            result = ingest(db, "S001", self.src)
            old = result["rendered"][0]["take"]
            self.assertTrue(db.verified_path(db.task(old)))
            for kind in ("silent", "none"):
                bad = self.dir / f"{kind}.mp4"
                fixture(bad, kind=kind)
                with self.assertRaises(StudioError):
                    ingest(db, "S001", bad, redo=True)
                self.assertEqual(db.heads("local")["S001"], old)
                self.assertTrue(db.verified_path(db.task(old)))

    def test_true_tail_and_coverage(self):
        fixture(self.src, d=2.0, audio=2.3)
        p = self.dir / "last.png"
        self.assertEqual(frame(self.src, p), 47)
        reference = self.dir / "compare.png"
        ff(["-i", self.src, "-vf", "reverse", "-frames:v", "1", "-update", "1", reference])
        self.assertEqual(digest(p), digest(reference))
        with self.assertRaises(StudioError):
            frame(self.src, self.dir / "bad.png", 48)
        long = self.dir / "long.mp4"
        fixture(long, d=12.0)
        chosen = sheet(long, self.dir / "grid.jpg")
        self.assertEqual(len(chosen), 6)
        self.assertEqual((chosen[0], chosen[-1]), (0, 287))

    def test_voice_boundaries(self):
        p = self.dir / "vo.wav"
        dest = self.dir / "vo2.wav"
        wav(p, 1)
        with self.assertRaises(StudioError):
            prepare_voice(p, dest, 12)
        length, _ = prepare_voice(p, dest, 30)
        self.assertLessEqual(length, 25)
        with self.assertRaises(StudioError):
            voice_bus([(1, dest), (2, dest)], 48, self.dir / "bad.wav")
        ok = self.dir / "ok.wav"
        voice_bus([(1, dest), (26, dest)], 52, ok)
        self.assertTrue(math.isclose(probe(ok)["seconds"], 52 / 24, abs_tol=0.001))

    def test_immutable_and_quarantined(self):
        f = create(self.root, draft("A sealed envelope", seconds=2))
        with Ledger(f) as db:
            plan = Planner(db).plan()
            first = local_run(db, plan)["rendered"][0]
            trial = edit(db, "sim")
            self.assertEqual(trial["state"], "SIMULATION")
            with self.assertRaises(StudioError):
                deliver(
                    db,
                    trial["id"],
                    reviewer="tester",
                    checks=REVIEW,
                    video_sha=trial["files"]["film.mp4"],
                )
            with self.assertRaises(StudioError):
                ingest(db, "S001", f.root / first["file"])

            def failed(job, path, film_id):
                path.write_bytes(b"partial")
                raise StudioError("FAKE", "Interrupted")

            with self.assertRaises(StudioError):
                local_run(db, Planner(db).plan(redo=["S001"]), renderer=failed)
            self.assertEqual(db.heads("sim")["S001"], first["take"])
            self.assertEqual(Planner(db).plan()["jobs"], [])

    def test_recorded_speech_mix_and_delivery(self):
        d = draft("Light glows.", seconds=2)
        d["assets"] = {
            name: dict(
                kind=kind,
                name=name,
                file=f"assets/{name}.wav",
                rights="original test stimulus",
                mood="soft",
            )
            for name, kind in (("read", "voice"), ("bed", "room"), ("score", "music"))
        }
        d.update(room={"asset": "bed"}, music={"mood": "soft"})
        d["chapters"][0]["shots"][0].update(
            speech={"mode": "voiceover", "asset": "read", "text": "Good night", "cue_in": 3}, fade_out=10
        )
        f = create(self.root, d)
        fixture(self.src, d=3.0)
        for name in d["assets"]:
            wav(self.root / "assets" / (name + ".wav"), 1.1)
        with Ledger(f) as db:
            ingest(db, "S001", self.src)
            r = edit(db, "local")
            self.assertEqual(r["state"], "REVIEW", r)
            timeline = read_json(self.root / r["folder"] / "timeline.json")
            self.assertTrue(timeline["burned"])
            self.assertEqual(timeline["tracks"]["music"]["asset"], "score")
            self.assertIn("Good night", (self.root / r["folder"] / "captions.srt").read_text("utf-8"))
            with self.assertRaises(StudioError):
                deliver(db, r["id"], reviewer="qa", checks=REVIEW, video_sha="bad")
            for asset in ("read", "bed", "score"):
                media = f.media(asset)
                original = media.read_bytes()
                try:
                    media.write_bytes(original + b"file changed")
                    # Only post is stale. Re-shooting the visuals would waste generated footage.
                    status = Planner(db, "local").status()
                    self.assertEqual(status["units"]["S001"], "CURRENT")
                    self.assertFalse(status["exports"][0]["inputs_current"])
                    with self.assertRaises(StudioError) as caught:
                        deliver(
                            db, r["id"], reviewer="qa", checks=REVIEW, video_sha=r["files"]["film.mp4"]
                        )
                    self.assertEqual(caught.exception.code, "STALE")
                finally:
                    media.write_bytes(original)
            self.assertTrue(Planner(db, "local").status()["exports"][0]["inputs_current"])
            summary = deliver(
                db, r["id"], reviewer="qa", checks=REVIEW, video_sha=r["files"]["film.mp4"]
            )
            self.assertTrue(Path(summary["video"]).exists())
            self.assertEqual(summary["state"], "DELIVERED")
            from h3studio.metrics import report

            stats = report(db, "local")
            self.assertEqual(stats["accepted_s"], 2)
            self.assertEqual(stats["ready_raw_s"], 3)
            self.assertIsNone(stats["accepted_s_per_estimated_cu"])
            from h3studio.project import restore, snapshot

            path = self.dir / "accepted.zip"
            packed = snapshot(db, path)
            copied = self.dir / "restored"
            restore(path, packed["sha256"], copied)
            with Ledger(Film.load(copied)) as restored:
                self.assertEqual(report(restored, "local")["accepted_s"], 2)
            Path(summary["video"]).write_bytes(b"damaged")
            self.assertRaises(StudioError, snapshot, db, self.dir / "damaged.zip")
            self.assertFalse(report(db, "local")["ok"])
            self.assertEqual(report(db, "local")["accepted_s"], 0)
            with self.assertRaises(StudioError):
                deliver(db, r["id"], reviewer="qa", checks=REVIEW, video_sha=r["files"]["film.mp4"])

    def test_no_voice_guide_never_passes(self):
        d = draft("A lantern", seconds=2)
        d["chapters"][0]["shots"][0].update(
            speech={"mode": "voiceover", "source": "system", "text": "Welcome"}
        )
        f = create(self.root, d)
        with Ledger(f) as db:
            local_run(db, Planner(db).plan())
            r = edit(db, "sim")
            self.assertFalse(r["ok"])
            self.assertEqual(r["technical"], "UNKNOWN")
            self.assertTrue(Path(r["video"]).exists())

    def test_music_without_dialogue(self):
        d = draft("Water", seconds=2)
        d["assets"]["sound"] = dict(
            name="sound", kind="music", file="assets/test.wav", rights="test only"
        )
        d["music"] = {"asset": "sound"}
        d["chapters"][0]["shots"][0]["speech"] = {"mode": "mute"}
        f = create(self.root, d)
        wav(self.root / "assets" / "test.wav")
        with Ledger(f) as db:
            local_run(db, Planner(db).plan())
            r = edit(db, "sim")
            self.assertGreater(r["qc"]["levels"]["lufs"], -55)
            self.assertEqual(r["technical"], "PASS")
        d["music"] = {"asset": "sound", "offset": 99}
        save(self.root / "film.json", d, replace=True)
        with Ledger(Film.load(self.root)) as db:
            with self.assertRaises(StudioError):
                edit(db, "sim")
