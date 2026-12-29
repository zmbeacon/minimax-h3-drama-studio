"""The model catalogue and the protocol are tested with byte fixtures. No actual GPU."""

import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from h3studio.draft import demo
from h3studio.film import Film
from h3studio.h3 import graph, verify_graph
from h3studio.util import StudioError, digest
from h3studio.worker import Comfy, available, resolve_output, run_authorized, stage_models


class WorkerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "read-only"
        self.ssd = self.root / "dest"
        self.cache.mkdir()
        self.ssd.mkdir()
        self.src = self.cache / "model.safetensors"
        self.src.write_bytes(b"small sample")
        self.models = {
            "a": {"path": self.src.name, "sha256": hashlib.sha256(b"small sample").hexdigest()}
        }
        mocked = patch("h3studio.worker.WEIGHTS", self.models)
        mocked.start()
        self.addCleanup(mocked.stop)
        f = Film(demo(), self.root)
        self.job = {"camera": f.compiled("S03"), "id": "t" + "0" * 22, "unit": "S03"}

    def test_read_only_and_reuse(self):
        before = (digest(self.src), self.src.stat().st_mtime_ns)
        self.assertEqual(
            stage_models(self.cache, self.ssd, self.models, time.time() + 10), len(b"small sample")
        )
        self.assertEqual(stage_models(self.cache, self.ssd, self.models, time.time() + 10), 0)
        self.assertEqual(before, (digest(self.src), self.src.stat().st_mtime_ns))
        self.assertEqual(list(self.cache.iterdir()), [self.src])
        with self.assertRaises(StudioError):
            stage_models(self.cache, self.cache / "oops", self.models, time.time() + 10)

    def test_inventory_is_not_a_checksum(self):
        from h3studio.worker import cache_report

        before = (digest(self.src), self.src.stat().st_mtime_ns)
        self.assertFalse(cache_report(self.models, self.cache)["verified"])
        self.assertEqual(cache_report(self.models, self.cache)["models"]["a"]["state"], "PRESENT")
        self.assertTrue(cache_report(self.models, self.cache, verify=True)["verified"])
        self.assertEqual(before, (digest(self.src), self.src.stat().st_mtime_ns))
        self.src.write_bytes(b"bad")
        self.assertEqual(
            cache_report(self.models, self.cache, verify=True)["models"]["a"]["state"], "MISMATCH"
        )
        self.src.write_bytes(b"")
        self.assertFalse(cache_report(self.models, self.cache)["ok"])
        self.assertEqual(cache_report(self.models, self.ssd)["problems"], ["a"])
        self.assertFalse(list(self.ssd.iterdir()))

    def test_corrupt_weight_and_deadline(self):
        with self.assertRaises(StudioError):
            stage_models(self.cache, self.ssd, self.models, 0)
        self.src.write_bytes(b"corrupt")
        with self.assertRaises(StudioError):
            stage_models(self.cache, self.ssd, self.models, time.time() + 10)
        self.assertFalse((self.ssd / self.src.name).exists())
        with self.assertRaises(StudioError):
            available(self.root / "absent", self.models)

    def test_unauthorized(self):
        with self.assertRaises(StudioError) as ex:
            run_authorized(None, None, None, None, None, consent="")
        self.assertEqual(ex.exception.code, "DISABLED")

    def test_single_terminal(self):
        base = self.root / "output"
        base.mkdir()
        p = base / "demo.mp4"
        p.write_bytes(b"video bytes")
        node = {"images": [{"filename": "demo.mp4", "type": "output"}]}
        self.assertEqual(resolve_output(base, node, ".mp4"), p)
        self.assertRaises(StudioError, resolve_output, base, {}, ".mp4")
        self.assertRaises(StudioError, resolve_output, base, dict(node, gifs=node["images"]), ".mp4")

    def test_api_projection(self):
        g = graph(self.job)
        inventory = {
            n["class_type"]: {"input": {"required": {k: ["TEST"] for k in n["inputs"]}}}
            for n in g.values()
        }
        inventory["LoadImage"]["input"]["required"] = {"image": [["not-yet-uploaded.png"]]}
        terminal = verify_graph(g, inventory)
        self.assertEqual(g[terminal]["class_type"], "SaveVideo")
        del inventory["LoadImage"]
        self.assertRaises(StudioError, verify_graph, g, inventory)

    def test_local_only_request_transport(self):
        import json

        adapter = Comfy(self.root, 8801)
        with (
            patch("h3studio.worker.http.client.HTTPConnection") as transport,
            patch.object(adapter, "prepare") as prep,
        ):
            conn = transport.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"prompt_id":"01020304"}'
            rid = adapter.submit(self.job, {}, 30)
            self.assertEqual(rid, "01020304")
            prep.assert_called_once()
            self.assertEqual(transport.call_args.args, ("127.0.0.1", 8801))
            sent = conn.request.call_args
            self.assertEqual(sent.args, ("POST", "/prompt"))
            self.assertEqual(json.loads(sent.kwargs["body"])["prompt"], graph(self.job))
            response.status = 503
            self.assertRaises(StudioError, adapter.api, "/history/01020304")
            self.assertEqual(conn.close.call_count, 2)

    def test_prepare_input_and_selected_tail(self):
        import shutil

        from h3studio.media import frame, probe
        from tests.test_media import fixture, wav

        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("CPU FFmpeg")
        movie = self.root / "movie.mp4"
        image = self.root / "a.png"
        voice = self.root / "sound.wav"
        fixture(movie)
        frame(movie, image, 8)
        wav(voice)
        adapter = Comfy(self.root, 1234)
        item = {"id": "t" + "a" * 22, "camera": {"refs": ["a", "voice"], "voice_ref": True}}
        adapter.prepare(item, {"a": image, "voice": voice})
        folder = self.root / "input"
        self.assertEqual(probe(folder / (item["id"] + "_0.png"), True)["frames"], 1)
        track = probe(folder / (item["id"] + "_1.wav"))
        self.assertEqual((track["hz"], track["channels"]), (32000, 1))
        tail = {"id": "t" + "b" * 22, "camera": {"refs": [], "from": "A", "tail_index": 8}}
        adapter.prepare(tail, {"A": movie})
        self.assertEqual(digest(image), digest(folder / (tail["id"] + "_tail.png")))

    def test_vm_provision_plan_without_pip_git_or_network(self):
        from h3studio.worker import LOCK, provision

        root = self.root / "vm" / "ComfyUI"
        root.mkdir(parents=True)
        (root / "requirements.txt").write_text(
            "torch>=2\ntorchaudio==2\ntorchvision\ntorchsde\ntransformers\n", encoding="utf-8"
        )
        calls = []

        def offline(args, cwd, timeout):
            calls.append([str(a) for a in args])
            self.assertEqual(cwd, root)
            self.assertGreater(timeout, 0)
            return (LOCK["comfyui"]["commit"] if "rev-parse" in args else "[]", "")

        with patch("h3studio.worker.command", side_effect=offline):
            executable, _ = provision(root, time.time() + 60)
            self.assertEqual(executable.name, "python")
            pinned = next(c for c in calls if "fetch" in c)
            self.assertEqual(pinned[-1], LOCK["comfyui"]["commit"])
            self.assertEqual(
                (root.parent / "dependencies.txt").read_text("utf-8").splitlines(),
                ["torchsde", "transformers"],
            )
            self.assertRaises(StudioError, provision, root, 1)
        with patch("h3studio.worker.command", return_value=("unexpected", "")):
            self.assertRaises(StudioError, provision, root, time.time() + 60)

    def test_server_cleanup_with_disconnected_doubles(self):
        import subprocess

        from h3studio.worker import server

        with (
            patch("h3studio.worker.socket.socket") as sock,
            patch("h3studio.worker.subprocess.Popen") as start,
            patch.object(Comfy, "api", return_value={"fake": {}}),
        ):
            listener = sock.return_value.__enter__.return_value
            listener.getsockname.return_value = ("127.0.0.1", 9999)
            proc = start.return_value
            proc.poll.return_value = None
            proc.wait.side_effect = [subprocess.TimeoutExpired("fake", 8), 0]
            with server(self.ssd, "mock-python", time.time() + 10) as client:
                self.assertEqual(client.port, 9999)
                self.assertIn("--offline", start.call_args.args[0])
                self.assertIn("--disable-all-custom-nodes", start.call_args.args[0])
                self.assertNotIn("0.0.0.0", start.call_args.args[0])
            proc.terminate.assert_called_once()
            proc.kill.assert_called_once()
            listener.bind.assert_called_once_with(("127.0.0.1", 0))

    def test_collect_checks_history(self):
        worker = Comfy(self.root / "fake", 1234)
        req = "0" * 32
        with patch.object(worker, "api", return_value={req: {"status": {"status_str": "error"}}}):
            with self.assertRaises(StudioError) as e:
                worker.collect(req, self.job, self.ssd / "demo.mp4", 10)
            self.assertEqual(e.exception.code, "REMOTE_FAILED")
        with patch.object(
            worker, "api", return_value={req: {"status": {"completed": True}, "outputs": {}}}
        ):
            with self.assertRaises(StudioError) as e:
                worker.collect(req, self.job, self.ssd / "demo.mp4", 10)
            self.assertEqual(e.exception.code, "OUTPUT")
        expected = worker.root / "output" / "actual.mp4"
        expected.parent.mkdir(parents=True)
        expected.write_bytes(b"fake")
        key = verify_graph(graph(self.job))
        reply = {
            req: {
                "status": {"completed": True},
                "outputs": {key: {"images": [{"type": "output", "filename": "actual.mp4"}]}},
            }
        }
        with patch.object(worker, "api", return_value=reply):
            worker.collect(req, self.job, self.ssd / "demo.mp4", 10)
        self.assertEqual((self.ssd / "demo.mp4").read_bytes(), b"fake")
