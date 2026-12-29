"""Exercise transport semantics without starting any external server."""

import tempfile
import unittest
from pathlib import Path

from h3studio.draft import create, demo, draft
from h3studio.exchange import LoopRenderer, packet_for, read_packet, receive, run_packet
from h3studio.film import Film
from h3studio.h3 import LOCK, graph, requirements, verify_graph, weight
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.util import StudioError, read_json, save
from tests.test_media import HAS_MEDIA


def nodes(g, cls):
    return [n["inputs"] for n in g.values() if n["class_type"] == cls]


class GraphTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.f = Film(demo(), self.root)

    def work(self, unit):
        return {"camera": self.f.compiled(unit), "id": "t" + "1" * 22, "unit": unit}

    def test_weight_closure(self):
        boards = [self.work(k) for k in self.f.parents]
        self.assertEqual(
            set(requirements(boards)),
            {"still", "still_vae", "video", "audio", "encoder", "reference", "fast", "frames"},
        )
        self.assertEqual(len(LOCK["weights"]), 9)
        self.assertEqual(len(LOCK["comfyui"]["commit"]), 40)
        for v in LOCK["weights"].values():
            self.assertRegex(v["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(v["path"].endswith(".safetensors"))

    def test_distinct_schedules(self):
        fast = graph(self.work("S01"))
        base = graph(self.work("S04"))
        cont = graph(self.work("S05"))
        for g, model, steps in [(fast, "fast", 8), (base, "reference", 20), (cont, "frames", 20)]:
            self.assertEqual(nodes(g, "UNETLoader")[0]["unet_name"], weight(model))
            self.assertEqual(nodes(g, "BasicScheduler")[0]["steps"], steps)
            self.assertFalse(nodes(g, "ModelAttentionBackend"))
            self.assertIn("audio", nodes(g, "CreateVideo")[0])
            self.assertFalse(nodes(g, "LoraLoaderModelOnly"))
        self.assertIn("first_frame", nodes(cont, "MiniMaxH3ImageToVideo")[0])
        self.assertEqual(nodes(fast, "BlockSparseAttention")[0]["selection"], "vsa")
        self.assertEqual(nodes(base, "BlockSparseAttention"), [])
        self.assertEqual(len(nodes(base, "LoadImage")), 3)
        self.assertIn("ref_images.ref_image_0", nodes(base, "MiniMaxH3ReferenceToVideo")[0])

    def test_turbo_text_only(self):
        d = draft("A train leaves.")
        self.f = Film(d, self.root)
        text = graph(self.work("S001"))
        self.assertEqual(nodes(text, "LoraLoaderModelOnly")[0]["lora_name"], weight("turbo"))
        self.assertFalse(nodes(text, "LoadImage"))
        self.assertRaises(StudioError, verify_graph, text, {})
        text["900"] = dict(class_type="LoadImage", inputs=dict(image="loose.png"))
        self.assertRaises(StudioError, verify_graph, text)

    def test_audio_binding_and_keyframes(self):
        d = demo()
        d["assets"]["keeperVoice"] = dict(
            kind="voice", name="keeper", file="assets/k.wav", rights="owned"
        )
        d["assets"]["shan"]["voice"] = "keeperVoice"
        d["chapters"][0]["shots"][0].update(mode="keyframes", first="port", last="booth")
        self.f = Film(d, self.root)
        voiced = graph(self.work("S03"))
        self.assertEqual(len(nodes(voiced, "LoadAudio")), 1)
        self.assertIn("ref_audios.ref_audio_0", nodes(voiced, "MiniMaxH3ReferenceToVideo")[0])
        inputs = nodes(graph(self.work("S01")), "MiniMaxH3ImageToVideo")[0]
        self.assertNotEqual(inputs["first_frame"], inputs["last_frame"])


class TransferTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "film"
        self.film = create(self.root, draft("First idea", seconds=8))
        self.db = Ledger(self.film).__enter__()
        self.addCleanup(self.db.__exit__, None, None, None)
        self.before = Planner(self.db, "loop").plan()
        self.batch = packet_for(self.db, self.before, self.before["approval"])
        self.worker = LoopRenderer(self.film.id)
        self.return_dir = self.root / "returned" / self.batch["ticket"]

    def run_work(self, **kw):
        return run_packet(
            Path(self.batch["folder"]), self.batch["digest"], self.root / "returned", self.worker, **kw
        )

    def accept(self):
        return receive(self.db, self.batch["ticket"], self.return_dir)

    def test_role_mismatch(self):
        with self.assertRaises(StudioError):
            read_packet(Path(self.batch["folder"]), self.batch["digest"], "h3")

    def test_packet_tamper(self):
        folder = Path(self.batch["folder"])
        (folder / "packet.json").write_bytes(b'{"project":"changed"}')
        with self.assertRaises(StudioError):
            self.run_work()
        self.assertFalse(self.worker.submitted)

    def test_graph_tamper(self):
        next((Path(self.batch["folder"]) / "graphs").iterdir()).write_bytes(b"{}")
        with self.assertRaises(StudioError):
            self.run_work()
        self.assertFalse(self.worker.submitted)

    def test_no_ack_no_duplicate_charge(self):
        def disconnect(job, bindings, budget):
            self.worker.submitted.append(job["id"])
            raise ConnectionError("server may already be rendering")

        self.worker.submit = disconnect
        with self.assertRaises(ConnectionError):
            self.run_work()
        with self.assertRaises(StudioError) as e:
            self.run_work()
        self.assertEqual(e.exception.code, "UNKNOWN")
        self.assertEqual(len(self.worker.submitted), 1)
        self.assertFalse(self.accept()["ok"])

    def test_session_deadline(self):
        report = self.run_work(session_start=1, clock=lambda: 2000)
        self.assertFalse(report["ok"])
        self.assertEqual(set(self.accept()["states"].values()), {"CANCELLED"})
        self.assertFalse(self.worker.submitted)
        self.assertEqual(self.db.usage("loop")["budget_basis_s"], 1999)

    def test_invalid_receipts_do_not_charge_the_ledger(self):
        self.run_work(session_start=1, clock=lambda: 2000)
        key = self.before["jobs"][0]["id"]
        path = self.return_dir / (key + ".json")
        good = read_json(path)
        for change in (
            {"state": "other"},
            {"elapsed_s": 8},
            {"session_elapsed_s": False},
            {"session_elapsed_s": -1},
        ):
            save(path, good | change, replace=True)
            with self.assertRaises(StudioError):
                self.accept()
            self.assertFalse(self.db.rows("SELECT * FROM sessions"))
            self.assertEqual(self.db.task(key)["state"], "AWAITING")
        save(path, good, replace=True)
        self.accept()
        self.assertEqual(len(self.db.rows("SELECT * FROM sessions")), 1)

    def test_no_dispatch_preflight_recovery(self):
        from unittest.mock import patch

        from h3studio.worker import _unused

        t = self.db.ticket(self.batch["ticket"])
        with patch("h3studio.worker.time.time", return_value=143):
            _unused(t, self.return_dir, 100, "MISSING_WEIGHTS")
        self.assertEqual(set(self.accept()["states"].values()), {"CANCELLED"})
        self.assertEqual(self.db.usage("loop")["budget_basis_s"], 43)
        self.assertEqual(self.db.usage("loop")["observed_s"], 0)
        p = Planner(self.db, "loop").plan()
        self.assertTrue(all(j["variation"] == 0 for j in p["jobs"]))
        self.assertFalse(self.worker.submitted)

    @unittest.skipUnless(HAS_MEDIA, "Requires ffmpeg")
    def test_receipts_partial_then_completion(self):
        collect = self.worker.collect

        def crash(req, job, dest, budget):
            if job["unit"] == "S002":
                raise ConnectionError("lost after ack")
            collect(req, job, dest, budget)

        self.worker.collect = crash
        with self.assertRaises(ConnectionError):
            self.run_work()
        old = self.accept()
        self.assertEqual(list(old["states"].values()), ["READY", "AWAITING"])
        self.assertFalse(old["ok"])
        self.worker.collect = collect
        self.run_work()
        self.run_work()
        self.assertEqual(len(self.worker.submitted), 2)
        # Simulate a power loss after media + sidecar creation but before SQLite commit.
        from shutil import copyfile

        from h3studio.engine import output_path

        j = self.before["jobs"][1]
        path = output_path(self.db, j)
        path.parent.mkdir(parents=True, exist_ok=True)
        copyfile(self.return_dir / (j["id"] + ".mp4"), path)
        path.with_name("take.json").write_bytes(b"incomplete")
        path.with_name("sheet.jpg").write_bytes(b"incomplete")
        self.assertTrue(self.accept()["ok"])
        self.assertEqual(read_json(path.with_name("take.json"))["job"], j)
        self.assertGreater(path.with_name("sheet.jpg").stat().st_size, 100)
        usage = self.db.usage("loop")
        self.assertEqual(self.db.usage("h3")["jobs"], 0)
        self.assertTrue(self.accept()["ok"])
        self.assertEqual(usage, self.db.usage("loop"))
        self.assertFalse(Planner(self.db, "loop").plan()["jobs"])

    @unittest.skipUnless(HAS_MEDIA, "Requires ffmpeg")
    def test_bad_receipt(self):
        self.run_work()
        key = self.before["jobs"][0]["id"]
        p = self.return_dir / (key + ".json")
        r = read_json(p)
        save(p, dict(r, approval="wrong"), replace=True)
        with self.assertRaises(StudioError):
            self.accept()
        self.assertFalse(self.db.heads("loop"))
        save(p, r, replace=True)
        (self.return_dir / (key + ".mp4")).write_bytes(b"broken")
        with self.assertRaises(StudioError):
            self.accept()

    def test_remote_error_stops_next(self):
        def fault(*args):
            raise StudioError("REMOTE_FAILED", "model failed")

        self.worker.collect = fault
        self.run_work()
        self.assertEqual(list(self.accept()["states"].values()), ["FAILED", "CANCELLED"])
        self.assertEqual(len(self.worker.submitted), 1)
