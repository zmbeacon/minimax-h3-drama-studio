"""Classify incomplete returns without settling a task. Automatic replay is limited to local loop."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .exchange import (
    LoopRenderer,
    _output,
    checked_receipt,
    read_packet,
    receipt_base,
    receive,
    run_packet,
)
from .util import StudioError, digest, fingerprint, inside, read_json, require


def _evidence(t, j, folder):
    key = j["id"]
    final = inside(folder, _output(j))
    receipt = inside(folder, key + ".json")
    intent = inside(folder, f"status/{key}/intent.json")
    ack = inside(folder, f"status/{key}/submitted.json")
    request = None
    if intent.is_file():
        lock = read_json(intent)
        require(
            isinstance(lock, dict) and lock.get("job") == receipt_base(t, j),
            "INTENT",
            "提交记录与原任务不一致",
        )
    if ack.is_file():
        data = read_json(ack)
        request = data.get("request") if isinstance(data, dict) else None
        require(isinstance(request, str) and 0 < len(request) <= 180, "ACK", "请求编号不完整")
        if t["backend"] == "loop":
            require(request == "loop-" + key, "ACK", "模拟请求编号不匹配")
    if receipt.is_file():
        record = checked_receipt(t, j, receipt)
        state = record["state"]
        if request:
            require(
                request == record.get("request") and state != "CANCELLED",
                "ACK",
                "请求记录与最终回执冲突",
            )
        if state == "READY":
            require(
                final.is_file() and digest(final) == record["sha256"], "DAMAGED", "回传媒体缺失或已变化"
            )
        return {
            "evidence": "RECEIPT",
            "result": state,
            "elapsed_s": record["elapsed_s"],
            "through_s": record.get("session_elapsed_s"),
            "media_checked": state == "READY",
        }
    if request:
        return {
            "evidence": "MEDIA_PENDING" if final.is_file() else "ACKNOWLEDGED",
            "request": request,
            "has_intent": intent.is_file(),
        }
    if intent.is_file():
        return {"evidence": "UNKNOWN_SUBMISSION"}
    return {"evidence": "ORPHAN_MEDIA" if final.is_file() else "NO_RECEIPT"}


def inspect_return(db, ticket, folder):
    """Check identities and media digests. Receive still performs full local media validation."""
    t = db.ticket(ticket)
    require(t["backend"] in ("h3", "loop"), "BACKEND", "仅支持已保留的模拟回环或 H3 批次")
    folder = Path(folder).resolve()
    states = []
    importing = []
    blocked = []
    prepared = set()
    for j in t["jobs"]:
        key = j["id"]
        local = db.task(key)["state"]
        item = {"unit": j["unit"], "id": key, "ledger": local}
        if local not in ("AWAITING", "UNKNOWN"):
            item.update(evidence="SETTLED", result=local)
        else:
            try:
                ev = _evidence(t, j, folder)
                item.update(ev)
            except StudioError as exc:
                item.update(evidence="INVALID", code=exc.code, message=str(exc))
            if item["evidence"] == "RECEIPT":
                waiting = [
                    v
                    for v in j["inputs"].values()
                    if v.startswith("t") and v not in prepared and db.task(v)["state"] != "READY"
                ]
                if item["result"] == "READY" and waiting:
                    item["waiting_for"] = waiting
                    blocked.append(key)
                else:
                    importing.append(key)
                    if item["result"] == "READY":
                        prepared.add(key)
            else:
                blocked.append(key)
        states.append(item)
    errors = any(x["evidence"] == "INVALID" for x in states)
    return {
        "ticket": ticket,
        "backend": t["backend"],
        "ok": not errors,
        "state": "CORRUPT"
        if errors
        else "INCOMPLETE"
        if blocked
        else "RECEIVABLE"
        if importing
        else "SETTLED",
        "units": states,
        "counts": dict(Counter(s["evidence"] for s in states)),
        "receivable": importing,
        "unresolved": blocked,
        "submitted": 0,
        "settled": 0,
        "note": "仅核对已有记录和媒体摘要。缺少回执不表示任务失败或未开始。receive 仍需在本机解码验收。",
    }


def resume_loop(db, ticket):
    """Only the original, locally created loop ticket may be resumed. Never reserve another ticket."""
    t = db.ticket(ticket)
    require(t["backend"] == "loop", "BACKEND", "仅能在本机继续模拟回环，不得在此重发真实批次")
    dest = inside(db.root, "inbox/" + ticket)
    rows = [db.task(j["id"]) for j in t["jobs"]]
    if all(r["state"] not in ("AWAITING", "UNKNOWN") for r in rows):
        return {**receive(db, ticket, dest), "backend": "loop", "submitted": 0, "resumed": False}
    require(db.film.revision == t["revision"], "STALE", "剧本已变，请核对旧回执")
    folder = inside(db.root, "outbox/" + ticket)
    raw = read_json(inside(folder, "packet.json"))
    require(isinstance(raw, dict) and raw.get("plan") == t, "PACKET", "发件箱与原始登记不同")
    token = fingerprint(raw)
    _, sources = read_packet(folder, token, "loop")
    # Bind external sources to the ledger or signed source digest, even before the first ack.
    for source, path in sources.items():
        expected = db.task(source)["checksum"] if source.startswith("t") else source
        require(digest(path) == expected, "PACKET", "输入与原始批次不同")
    for row, job in zip(rows, t["jobs"], strict=True):
        evidence = _evidence(t, job, dest)
        state = evidence["evidence"]
        require(
            row["state"] != "LOST"
            and (
                row["state"] in ("AWAITING", "UNKNOWN")
                or state == "RECEIPT"
                and evidence["result"] == row["state"]
            ),
            "RECEIPT",
            "已结算任务不能再次提交",
        )
        require(
            state not in ("ORPHAN_MEDIA", "UNKNOWN_SUBMISSION") and evidence.get("has_intent", True),
            "UNKNOWN",
            "提交或媒体记录不完整，请先核对，禁止重发",
            task=job["id"],
        )
    worker = LoopRenderer(db.film.id)
    run_packet(folder, token, inside(db.root, "inbox"), worker)
    return {
        **receive(db, ticket, dest),
        "backend": "loop",
        "submitted": len(worker.submitted),
        "resumed": True,
    }
