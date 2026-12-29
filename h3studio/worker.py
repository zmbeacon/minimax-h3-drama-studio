"""Explicit, VM-side adapter for the isolated Colab notebook. Import has no side effects.

There is no public server or user-supplied service URL. All media and paths are local.
Only the notebook's consent cell can provision the one-shot runtime. See docs/COLAB.md.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from .exchange import read_packet, receipt_base, run_packet
from .h3 import LOCK, WEIGHTS, graph, names_for, verify_graph
from .media import LOCAL, command, ff, frame
from .util import StudioError, canonical, digest, inside, loads, now, require, save, staged_file


def cache_report(models, cache=None, *, verify=False):
    """Read exactly the locked paths. Presence is not a successful checksum test."""
    require(not verify or cache is not None, "CACHE", "完整校验需要 --cache")
    rows = {}
    problems = []
    total = 0
    for key in models:
        item = WEIGHTS[key]
        state = "CATALOGUE"
        size = None
        if cache is not None:
            file = inside(cache, item["path"])
            if not file.is_file():
                state = "MISSING"
            else:
                size = file.stat().st_size
                total += size
                state = "PRESENT" if size else "EMPTY"
                if verify and size:
                    state = "VERIFIED" if digest(file) == item["sha256"] else "MISMATCH"
            if state in ("MISSING", "EMPTY", "MISMATCH"):
                problems.append(key)
        rows[key] = {**item, "state": state, "bytes": size}
    return {
        "ok": not problems,
        "verified": bool(verify and rows and not problems),
        "models": rows,
        "problems": problems,
        "present_bytes": total if cache is not None else None,
        "read_only": True,
        "gpu": False,
        "network": False,
        **({"code": "CACHE_NOT_READY"} if problems else {}),
    }


def available(cache, models):
    """Metadata only. The cache is never opened for writing."""
    sources = {}
    missing = []
    for name in models:
        item = WEIGHTS[name]
        path = inside(cache, item["path"])
        if not path.is_file() or path.stat().st_size < 1:
            missing.append(item["path"])
        else:
            sources[name] = path
    require(not missing, "MISSING_WEIGHTS", "只读模型仓中缺少权重，请先补齐", missing=missing)
    return sources


def separate(cache, *outputs):
    for path in outputs:
        a, b = cache.resolve(), path.resolve()
        require(
            not a.is_relative_to(b) and not b.is_relative_to(a), "CACHE", "模型仓和工程输出必须互相独立"
        )


def stage_models(cache, dest, models, deadline):
    separate(cache, dest)
    sources = available(cache, models)
    needs = []
    for k, p in sources.items():
        target = inside(dest, WEIGHTS[k]["path"])
        if target.is_file():
            require(digest(target) == WEIGHTS[k]["sha256"], "WEIGHT_HASH", f"{target.name} 校验不通过")
        else:
            needs.append((k, p, target))
    total = sum(p.stat().st_size for _, p, _ in needs)
    require(
        shutil.disk_usage(dest).free >= total + 3 * 1024**3, "DISK", "临时磁盘空间不足，不能暂存本批模型"
    )
    for k, p, target in needs:
        sha = hashlib.sha256()
        with staged_file(target) as tmp, p.open("rb") as source, tmp.open("wb") as out:
            while buf := source.read(8 * 1024**2):
                require(time.time() < deadline, "DEADLINE", "模型准备超时，未提交生成")
                sha.update(buf)
                out.write(buf)
            require(
                sha.hexdigest() == WEIGHTS[k]["sha256"],
                "WEIGHT_HASH",
                f"{p.name} 校验不通过，未修改模型仓",
            )
    return total


def resolve_output(base, node, suffix):
    candidates = []
    for group in ("videos", "images", "gifs"):
        for item in node.get(group, []):
            if item.get("type") != "output":
                continue
            name = item.get("filename", "")
            if not name.endswith(suffix) or Path(name).name != name:
                continue
            path = inside(base, "/".join(filter(None, [item.get("subfolder"), name])))
            if path.is_file() and path.stat().st_size:
                candidates.append(path)
    require(len(candidates) == 1, "OUTPUT", "保存节点未返回唯一可用输出。请核对任务编号，禁止重发")
    return candidates[0]


class Comfy:
    backend = "h3"

    def __init__(self, root, port):
        self.root = Path(root)
        self.port = port
        self.inventory = None
        self.lock_file = self.root.parent / "worker.lock"

    def api(self, name, timeout=30, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(
                "GET" if data is None else "POST",
                name,
                body=None if data is None else canonical(data),
                headers={"Content-Type": "application/json"},
            )
            r = conn.getresponse()
            require(r.status == 200, "COMFY", f"本机 ComfyUI {name} HTTP {r.status}，请核对任务记录")
            return loads(r.read())
        finally:
            conn.close()

    def prepare(self, job, bindings):
        target = self.root / "input"
        target.mkdir(exist_ok=True)
        for ref, name in names_for(job).items():
            source = bindings[ref]
            args = (
                ["-ar", "32000", "-ac", "1", "-c:a", "pcm_s16le"]
                if name.endswith(".wav")
                else ["-frames:v", "1", "-update", "1"]
            )
            ff([*LOCAL, "-i", source, *args, inside(target, name)])
        spec = job["camera"]
        if "from" in spec:
            frame(bindings[spec["from"]], inside(target, job["id"] + "_tail.png"), spec["tail_index"])

    def submit(self, job, bindings, budget):
        start = time.monotonic()
        self.prepare(job, bindings)
        g = graph(job)
        verify_graph(g, self.inventory)
        left = budget - (time.monotonic() - start)
        require(left > 0, "DEADLINE", "提交前时间已到")
        r = self.api("/prompt", min(30, left), {"prompt": g, "client_id": job["id"]})
        return r["prompt_id"]

    def collect(self, request, job, target, budget):
        require(re.fullmatch("[0-9a-fA-F-]{8,64}", request), "REQUEST", "无效请求编号")
        terminal = verify_graph(graph(job))
        end = time.monotonic() + budget
        while (left := end - time.monotonic()) > 0:
            item = self.api("/history/" + request, min(15, left)).get(request)
            if not item:
                time.sleep(min(2, left))
                continue
            status = item.get("status", {})
            require(
                status.get("status_str") != "error", "REMOTE_FAILED", "本机 ComfyUI 已明确返回运行失败"
            )
            if not status.get("completed"):
                time.sleep(min(2, left))
                continue
            node = item.get("outputs", {}).get(terminal, {})
            src = resolve_output(self.root / "output", node, target.suffix)
            shutil.copyfile(src, target)
            return
        raise StudioError("UNKNOWN", "查询超时，保留原任务编号。不要重新提交")


def _remaining(deadline):
    left = int(deadline - time.time())
    require(left > 0, "DEADLINE", "已达本批次时间上限")
    return left


def _unused(t, dest, started, reason):
    """Only legal before dispatch. No guessing about work that may have reached the model."""
    duration = round(max(0, time.time() - started), 3)
    for j in t["jobs"]:
        record = {
            **receipt_base(t, j),
            "state": "CANCELLED",
            "reason": "Not submitted: " + reason,
            "elapsed_s": 0,
            "session_elapsed_s": duration,
            "ended": now(),
        }
        save(dest / (j["id"] + ".json"), record)


def provision(root, deadline):
    """Install the pinned core only in an isolated, disposable VM directory."""
    pin = LOCK["comfyui"]
    root.mkdir(exist_ok=True, parents=True)

    def run(args):
        return command(args, cwd=root, timeout=_remaining(deadline))[0]

    if not (root / ".git").exists():
        run(["git", "init", "--quiet"])
        run(["git", "fetch", "--depth=1", "--no-tags", pin["source"] + ".git", pin["commit"]])
        run(["git", "checkout", "--detach", pin["commit"]])
    require(
        run(["git", "rev-parse", "HEAD"]).strip() == pin["commit"], "COMFY_VERSION", "运行时版本不符"
    )
    venv = root.parent / "python"
    python = venv / "bin" / "python"
    if not python.exists():
        run([sys.executable, "-m", "venv", "--system-site-packages", venv])
    reqs = (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
    # Preserve the CUDA-matched Colab torch distribution. Record resolved versions in the receipt folder.
    reqs = [s for s in reqs if not re.match(r"^\s*(torch|torchaudio|torchvision)(?=\s|[=<>~!]|$)", s)]
    txt = root.parent / "dependencies.txt"
    txt.write_text("\n".join(reqs) + "\n", encoding="utf-8")
    run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-r", txt])
    return python, run([python, "-m", "pip", "list", "--format=json"])


@contextlib.contextmanager
def server(root, python, deadline):
    with socket.socket(socket.AF_INET) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with (root.parent / "server.log").open("ab") as log:
        proc = subprocess.Popen(
            [
                python,
                "main.py",
                "--listen",
                "127.0.0.1",
                "--port",
                str(port),
                "--disable-auto-launch",
                "--disable-all-custom-nodes",
                "--offline",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=root,
        )
        try:
            client = Comfy(root, port)
            end = min(deadline, time.time() + 180)
            while time.time() < end:
                require(proc.poll() is None, "SERVER", "ComfyUI 启动失败，请查看临时 server.log")
                try:
                    client.inventory = client.api("/object_info", 15)
                    break
                except (OSError, http.client.HTTPException):
                    time.sleep(1)
            require(client.inventory, "SERVER", "未取得 ComfyUI 节点清单")
            yield client
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def run_authorized(packet, expected_digest, cache, return_root, started, *, consent):
    """Run only in the user's own interactive Colab. Never called by the local CLI."""
    require(
        consent == "RUN THIS BATCH"
        and "google.colab" in sys.modules
        and sys.platform == "linux"
        and Path("/content").is_dir(),
        "DISABLED",
        "只能在授权的 Colab 运行时中启动",
    )
    t, _ = read_packet(packet, expected_digest, "h3")
    require(started <= time.time() and started >= time.time() - 1800, "CLOCK", "会话已超时")
    require(t["estimate"]["wall_limit_s"] <= 1800, "WALL_LIMIT", "当前试拍每批最多 1800 秒")
    deadline = started + t["estimate"]["wall_limit_s"]
    dest = inside(return_root, t["ticket"])
    vm = Path("/content") / ("h3-" + t["ticket"])
    separate(cache, vm, return_root)
    require(not dest.exists(), "RESUME", "已存在该批的回执。请先回收，禁止在新会话重跑")
    dest.mkdir(parents=True, exist_ok=False)
    with contextlib.ExitStack() as stack:
        try:
            require(t["estimate"]["jobs_s"] <= _remaining(deadline), "DEADLINE", "会话剩余时间不足")
            available(cache, t["models"])
            gpu = command(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]
            )[0].strip()
            require(
                "A100" in gpu and len(gpu.splitlines()) == 1,
                "GPU",
                "首轮仅针对一张已批准的 A100，未提交生成",
            )
            root = vm / "ComfyUI"
            python, packages = provision(root, deadline)
            weights = root / "models"
            weights.mkdir(exist_ok=True)
            staged = stage_models(cache, weights, t["models"], deadline)
            worker = stack.enter_context(server(root, python, deadline))
            for job in t["jobs"]:
                verify_graph(graph(job), worker.inventory)
            save(
                dest / "environment.json",
                {
                    "gpu": gpu,
                    "core": LOCK["comfyui"],
                    "model_bytes": staged,
                    "packages": json.loads(packages),
                    "setup_s": round(time.time() - started, 3),
                },
            )
        except Exception as exc:
            _unused(t, dest, started, exc.code if isinstance(exc, StudioError) else type(exc).__name__)
            raise
        # Once dispatch starts, only run_packet can create a final receipt.
        return run_packet(packet, expected_digest, return_root, worker, session_start=started)
