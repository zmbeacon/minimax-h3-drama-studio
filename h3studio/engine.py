"""The only way a candidate becomes available to an editor."""

from __future__ import annotations

import time
from pathlib import Path

from .ledger import Ledger
from .media import capabilities, check_asset, inspect_take, sheet
from .plan import Planner, confirm, ref_files
from .previz import render_proxy
from .util import copy_checked, digest, inside, require, save, staged_file


def check_inputs(db, job):
    """Just-in-time verification. The media may have changed since planning."""
    for key, sha in ref_files(db.film, job["unit"]).items():
        require(sha == job["inputs"][key], "INPUT_DRIFT", f"{key} 在计划之后已改变")
    for dep in db.film.parents[job["unit"]]:
        path = db.verified_path(db.task(job["inputs"][dep]))
        require(path, "INPUT_DRIFT", f"上游 {dep} 没有可核对的已完成版本")


def precheck(db, plan):
    seen = set()
    for j in plan["jobs"]:
        for ref in db.film.refs(j["unit"]):
            item = db.film.assets[ref]
            if ref not in seen and "file" in item:
                info = check_asset(db.film.media(ref), item["kind"])
                if item["kind"] == "voice":
                    require(
                        0.5 <= info["seconds"] <= 15, "VOICE_LENGTH", f"{ref} 请选择 0.5–15 秒的参考声音"
                    )
                seen.add(ref)
    # Check planned post sources locally without ever staging dialogue or music in the packet.
    for ref, sha in plan.get("post_sources", {}).items():
        path = db.film.media(ref)
        require(digest(path) == sha, "INPUT_DRIFT", f"{ref} 已变更")
        check_asset(path, db.film.assets[ref]["kind"])


def output_path(db, job):
    kind = job["camera"]["type"]
    ext = "png" if kind == "image" else "mp4"
    return inside(db.root, f"takes/{job['unit']}/{job['id']}/source.{ext}")


def accept_file(db, job, path, seconds, *, session_s=None):
    """Reject failed technical takes without changing any previously selected file."""
    # Only derived files of the same pending reservation can be reconstructed after a crash.
    row = db.task(job["id"])
    require(
        row["state"] in ("RUNNING", "AWAITING", "UNKNOWN")
        and row["spec"] == job
        and path == output_path(db, job),
        "TERMINAL",
        "仅允许写入已预留且尚未结算的候选",
    )
    meta = inspect_take(path, job["camera"])
    require(
        row["backend"] in ("sim", "loop") or not meta["media"].get("simulation"),
        "SIM_SOURCE",
        "不能将标有模拟来源的文件视为实拍",
    )
    if meta["verdict"] == "PASS" and job["camera"]["type"] == "video":
        preview = path.with_name("sheet.jpg")
        meta["sample_frames"] = sheet(path, preview, meta["media"]["frames"], replace=True)
        meta["sheet"] = preview.relative_to(db.root).as_posix()
    checksum = digest(path)
    record = {"job": job, "media_sha256": checksum, "quality": meta, "observed_seconds": seconds}
    save(path.with_name("take.json"), record, replace=True)
    ok = meta["verdict"] == "PASS"
    db.finish(
        job["id"],
        "READY" if ok else "REJECTED",
        path=path.relative_to(db.root).as_posix(),
        checksum=checksum,
        report=meta,
        cost=seconds,
        session_s=session_s,
        reason=" ".join(meta["issues"]),
    )
    require(ok, "TAKE_QC", f"{job['unit']} 未通过技术验收", report=meta)
    return record


def local_run(db: Ledger, plan, *, files=None, renderer=render_proxy, progress=None):
    backend = plan["backend"]
    require(backend in ("local", "sim"), "BACKEND", "本地执行仅接受模拟或导入")
    done = []
    if not plan["jobs"]:
        return {"backend": backend, "rendered": [], "skipped": plan["skipped"]}
    if backend == "local":
        require(
            set(files or {}) == {j["unit"] for j in plan["jobs"] if j["camera"].get("mode") != "layers"},
            "FILES",
            "仅导入指定任务对应的文件",
        )
    has_layers = any(j["camera"].get("mode") == "layers" for j in plan["jobs"])
    caps = capabilities("layers" if has_layers else "simulate" if backend == "sim" else "qc")
    require(caps["ok"], "TOOL_MISSING", f"需要 {caps['missing']}")
    precheck(db, plan)
    confirm(db, plan, plan["approval"])
    ticket = db.reserve(plan)
    for i, job in enumerate(ticket["jobs"]):
        start = time.monotonic()
        key = job["unit"]
        try:
            db.start_local(job["id"])
            if progress:
                progress(i + 1, len(ticket["jobs"]), key)
            check_inputs(db, job)
            path = output_path(db, job)
            if job["camera"].get("mode") == "layers":
                from .layers import compose

                with staged_file(path) as tmp:
                    compose(db.film, job, tmp, sim=backend == "sim")
                check_inputs(db, job)
            elif backend == "sim":
                with staged_file(path) as tmp:
                    renderer(job, tmp, db.film.id)
            else:
                src = Path(files[key]).resolve()
                ext = {".mp4"} if job["camera"]["type"] == "video" else {".png"}
                require(src.is_file() and src.suffix.lower() in ext, "FILES", f"{key} 需要 {ext}")
                # Synthetic takes must not be promoted by selecting a different channel.
                source_hash = digest(src)
                require(
                    not db.rows(
                        "SELECT 1 FROM tasks WHERE backend IN ('sim','loop') AND checksum=?",
                        (source_hash,),
                    )
                    and not db.rows(
                        "SELECT 1 FROM exports WHERE backend IN ('sim','loop') AND instr(record,?)>0",
                        (source_hash,),
                    ),
                    "SIM_SOURCE",
                    "不能将本项目模拟素材重新标为实拍",
                )
                copy_checked(src, path, source_hash)
            record = accept_file(db, job, path, round(time.monotonic() - start, 3))
            done.append(
                {
                    "unit": key,
                    "take": job["id"],
                    "file": path.relative_to(db.root).as_posix(),
                    "technical": record["quality"]["verdict"],
                    "selected": db.heads(backend).get(key) == job["id"],
                }
            )
        except BaseException as exc:
            if db.task(job["id"])["state"] == "RUNNING":
                db.finish(
                    job["id"], "FAILED", reason=str(exc)[:400], cost=round(time.monotonic() - start, 3)
                )
            for rest in ticket["jobs"][i + 1 :]:
                db.finish(
                    rest["id"], "CANCELLED", reason=f"Stopped before submission after {key}", cost=0
                )
            raise
    return {
        "backend": backend,
        "ticket": ticket["ticket"],
        "rendered": done,
        "skipped": plan["skipped"],
        "affected": plan["affected"],
        "gpu_seconds": 0,
    }


def ingest(db, key, file, *, redo=False):
    p = Planner(db, "local").plan(**{"redo" if redo else "only": [key]})
    require(p["jobs"], "EXISTS", "已有可用版本，添加新候选需要明确指定 --redo")
    return local_run(db, p, files={key: file})


def media_for_cut(db, backend, keys):
    p = Planner(db, backend)
    states = p.inspect(keys)
    outstanding = {k: v for k, v in states.items() if v != "CURRENT"}
    require(not outstanding, "STALE", "所需素材缺失、过期或损坏，不能进入后期", units=outstanding)
    return {k: db.task(p.heads[k]) for k in keys}
