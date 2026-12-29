"""Data-only packets between a local project owner and an ephemeral renderer.

The local ledger is authoritative. An authenticated user transports the ticket folder.
Checksums detect damage and mix-ups, not hostile authorship. Never run code from a ticket.
"""

from __future__ import annotations

import math
import os
import re
import tempfile
import time
from pathlib import Path

from .engine import accept_file, output_path, precheck
from .h3 import MODEL_LOCK, graph, requirements
from .ledger import Ledger
from .media import inspect_take
from .plan import confirm
from .previz import render_proxy
from .util import (
    StudioError,
    clean_id,
    copy_checked,
    digest,
    exclusive,
    fingerprint,
    inside,
    now,
    read_json,
    require,
    save,
    staged_file,
)


def packet_for(db, plan, approval):
    """Reserve only after media and budget checks. Publishing a packet cannot start a VM."""
    require(plan["backend"] in ("loop", "h3"), "BACKEND", "请选择 loop 或 h3")
    require(plan["jobs"], "EMPTY", "没有待执行任务")
    confirm(db, plan, approval)
    precheck(db, plan)
    refs = {}
    queued = {j["id"] for j in plan["jobs"]}
    for job in plan["jobs"]:
        for k, binding in job["inputs"].items():
            if binding in queued or binding in refs:
                continue
            if binding.startswith("t"):
                prev = db.task(binding)
                path = db.verified_path(prev)
                require(
                    path and prev["backend"] == plan["backend"] and prev["unit"] == k,
                    "STALE",
                    f"{k} 输入失效",
                )
                checksum = prev["checksum"]
            else:
                path = db.film.media(k)
                checksum = binding
            refs[binding] = (path, checksum)
    queue = inside(db.root, "outbox")
    queue.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=queue) as td:
        content = Path(td) / "batch"
        content.mkdir()
        sources = {}
        for token, (path, sha) in refs.items():
            rel = "inputs/" + token + path.suffix.lower()
            copy_checked(path, content / rel, sha)
            sources[token] = {"file": rel, "sha256": sha}
        for job in plan["jobs"]:
            save(content / "graphs" / (job["id"] + ".json"), graph(job))
        confirm(db, plan, approval)
        t = db.reserve(plan)
        try:
            package = {"plan": t, "sources": sources, "format": 1}
            stamp = fingerprint(package)
            save(content / "packet.json", package)
            dst = inside(queue, t["ticket"])
            os.rename(content, dst)
        except BaseException:
            for j in t["jobs"]:
                db.finish(j["id"], "CANCELLED", cost=0, reason="Local packet creation failed")
            raise
    return {
        "ticket": t["ticket"],
        "backend": plan["backend"],
        "folder": str(dst),
        "digest": stamp,
        "units": [j["unit"] for j in plan["jobs"]],
        "models": plan["models"],
        "estimate": plan["estimate"],
    }


def read_packet(folder: Path, token: str, backend):
    doc = read_json(inside(folder, "packet.json"))
    require(fingerprint(doc) == token, "PACKET", "任务包校验失败")
    t = doc["plan"]
    require(
        doc["format"] == 1 and t["backend"] == backend and t["model_lock"] == MODEL_LOCK,
        "PACKET",
        "项目协议、模型版本或后端不符",
    )
    require(
        t["approval"] == fingerprint({k: v for k, v in t.items() if k not in ("ticket", "approval")}),
        "APPROVAL",
        "请求与确认的计划不一致",
    )
    require(re.fullmatch(r"b[0-9a-f]{20}", t["ticket"]) and t["jobs"], "PACKET", "批次无效")
    require(t["models"] == requirements(t["jobs"]), "WEIGHT", "依赖清单和工作流不一致")
    available = {}
    for key, entry in doc["sources"].items():
        file = inside(folder, entry["file"])
        require(file.is_file() and digest(file) == entry["sha256"], "PACKET", "素材传输不完整")
        available[key] = file
    known = set(available)
    for job in t["jobs"]:
        clean_id(job["unit"])
        require(
            job["id"] not in known and set(job["inputs"].values()) <= known,
            "ORDER",
            "任务依赖缺失或乱序",
        )
        require(
            read_json(inside(folder, "graphs/" + job["id"] + ".json")) == graph(job),
            "GRAPH",
            "工作流已改变",
        )
        known.add(job["id"])
    return t, available


def receipt_base(plan, job):
    return {
        "ticket": plan["ticket"],
        "approval": plan["approval"],
        "id": job["id"],
        "unit": job["unit"],
        "backend": plan["backend"],
        "key": job["key"],
        "graph": fingerprint(graph(job)),
    }


def _output(job):
    return job["id"] + (".png" if job["camera"]["type"] == "image" else ".mp4")


class LoopRenderer:
    """A disconnected transport double. It cannot be selected for an h3 receipt."""

    backend = "loop"

    def __init__(self, project):
        self.project = project
        self.submitted = []

    def submit(self, job, bindings, budget):
        require(budget > 0, "TIMEOUT", "模拟计时超出")
        self.submitted.append(job["id"])
        return "loop-" + job["id"]

    def collect(self, request, job, target, budget):
        require(request == "loop-" + job["id"] and budget > 0, "TIMEOUT", "模拟请求过期")
        render_proxy(job, target, self.project)


def run_packet(folder, token, return_root, renderer, *, session_start=None, clock=time.time):
    folder = Path(folder).resolve()
    t, available = read_packet(folder, token, renderer.backend)
    dest = inside(Path(return_root), t["ticket"])
    dest.mkdir(exist_ok=True, parents=True)
    outcomes = {}
    with exclusive(getattr(renderer, "lock_file", dest / "worker.lock")):
        stamp = dest / "start.json"
        if not stamp.exists():
            save(
                stamp,
                {"start": session_start if session_start is not None else clock(), "digest": token},
            )
        session = read_json(stamp)
        require(session["digest"] == token, "PACKET", "回执目录属于另一批次")
        deadline = session["start"] + t["estimate"]["wall_limit_s"]
        stopped = None
        for job in t["jobs"]:
            jid = job["id"]
            base = receipt_base(t, job)
            receipt = dest / (jid + ".json")
            work = dest / "status" / jid
            intent = work / "intent.json"
            ack = work / "submitted.json"
            final = dest / _output(job)
            if receipt.exists():
                record = read_json(receipt)
                require(all(record.get(k) == v for k, v in base.items()), "RECEIPT", "批次回执不匹配")
                if record["state"] == "READY":
                    require(
                        final.is_file() and digest(final) == record["sha256"],
                        "RECEIPT",
                        "已完成的文件损坏，不能重新提交",
                    )
                    available[jid] = final
                else:
                    stopped = "previous failure"
                outcomes[jid] = record["state"]
                continue
            if intent.exists() and not ack.exists():
                # An external submit may have succeeded before the ID reached disk.
                raise StudioError(
                    "UNKNOWN", "请求已发起但没有可核对的编号，请先核实，不能盲目重试", task=jid
                )
            if not intent.exists() and (stopped or deadline - clock() < job["estimate_s"]):
                stopped = stopped or "budget exhausted"
                save(
                    receipt,
                    {
                        **base,
                        "state": "CANCELLED",
                        "reason": stopped,
                        "elapsed_s": 0,
                        "ended": now(),
                        "session_elapsed_s": round(max(0, clock() - session["start"]), 3),
                    },
                )
                outcomes[jid] = "CANCELLED"
                continue
            if not ack.exists():
                bindings = {k: available[v] for k, v in job["inputs"].items()}
                save(intent, {"start": clock(), "job": base})
                request = renderer.submit(job, bindings, deadline - clock())
                require(isinstance(request, str) and request, "UNKNOWN", "未获得请求编号，禁止自动重试")
                save(ack, {"request": request})
            request = read_json(ack)["request"]
            info = read_json(intent)
            require(info["job"] == base, "RECEIPT", "请求标识不匹配")
            try:
                if not final.exists():
                    require(deadline > clock(), "UNKNOWN", "批次时间已到，保留待核对状态")
                    with staged_file(final) as tmp:
                        renderer.collect(request, job, tmp, deadline - clock())
                quality = inspect_take(final, job["camera"])
                good = quality["verdict"] == "PASS"
                state = "READY" if good else "REJECTED"
                result = {
                    "sha256": digest(final),
                    "state": state,
                    "qc": quality,
                    "reason": " ".join(quality["issues"]),
                }
            except StudioError as exc:
                if exc.code != "REMOTE_FAILED":
                    raise
                result = {"state": "FAILED", "reason": str(exc)[:300]}
            elapsed = max(0, clock() - info["start"])
            record = {
                **base,
                **result,
                "request": request,
                "elapsed_s": round(elapsed, 3),
                "session_elapsed_s": round(max(0, clock() - session["start"]), 3),
                "ended": now(),
            }
            save(receipt, record)
            if record["state"] == "READY":
                available[jid] = final
            else:
                stopped = "Stopped after " + job["unit"]
            outcomes[jid] = record["state"]
        return {
            "return_folder": str(dest),
            "states": outcomes,
            "ok": all(x == "READY" for x in outcomes.values()),
        }


def loopback(db: Ledger, packet):
    require(packet["backend"] == "loop", "BACKEND", "本地回环只处理模拟任务")
    return run_packet(
        Path(packet["folder"]), packet["digest"], inside(db.root, "inbox"), LoopRenderer(db.film.id)
    )


def checked_receipt(t, j, receipt):
    record = read_json(receipt)
    require(
        isinstance(record, dict) and all(record.get(k) == v for k, v in receipt_base(t, j).items()),
        "RECEIPT",
        "回执与已授权任务不匹配",
    )
    state = record.get("state")
    cost = record.get("elapsed_s")
    require(
        type(cost) in (float, int) and 0 <= cost < 864000 and math.isfinite(cost), "COST", "无效耗时"
    )
    through = record.get("session_elapsed_s")
    if through is not None:
        require(
            type(through) in (float, int) and cost <= through < 864000 and math.isfinite(through),
            "COST",
            "会话耗时无效或短于任务耗时",
        )
    require(state in ("READY", "FAILED", "REJECTED", "CANCELLED"), "RECEIPT", "无法识别任务结果")
    require(state != "CANCELLED" or cost == 0, "COST", "未启动任务出现耗时")
    if state == "READY":
        require(
            isinstance(record.get("sha256"), str) and re.fullmatch("[a-f0-9]{64}", record["sha256"]),
            "RECEIPT",
            "缺少有效媒体摘要",
        )
    return record


def receive(db: Ledger, ticket, folder):
    """Accept a subset of receipts in submission order. An absent receipt is never proof of failure."""
    t = db.ticket(ticket)
    require(t["backend"] in ("h3", "loop"), "RECEIPT", "不是远程批次")
    folder = Path(folder).resolve()
    states = {}
    for j in t["jobs"]:
        key = j["id"]
        row = db.task(key)
        if row["state"] not in ("AWAITING", "UNKNOWN"):
            states[key] = row["state"]
            continue
        receipt = inside(folder, key + ".json")
        if not receipt.exists():
            states[key] = "AWAITING"
            continue
        record = checked_receipt(t, j, receipt)
        state = record["state"]
        cost = record["elapsed_s"]
        through = record.get("session_elapsed_s")
        if state in ("CANCELLED", "FAILED", "REJECTED"):
            db.finish(
                key,
                state,
                cost=cost,
                session_s=through,
                reason=str(record.get("reason", ""))[:400],
                report=record.get("qc"),
            )
        else:
            if any(v.startswith("t") and db.task(v)["state"] != "READY" for v in j["inputs"].values()):
                states[key] = "WAITING_FOR_INPUT"
                continue
            file = inside(folder, _output(j))
            require(
                file.is_file() and digest(file) == record["sha256"], "DAMAGED", "回传媒体与校验值不符"
            )
            path = output_path(db, j)
            if path.exists():
                require(digest(path) == record["sha256"], "COLLISION", "已存在不同内容的候选")
            else:
                copy_checked(file, path, record["sha256"])
            accept_file(db, j, path, cost, session_s=through)
        states[key] = state
    return {"ticket": ticket, "ok": all(v == "READY" for v in states.values()), "states": states}
