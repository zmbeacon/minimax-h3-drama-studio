"""One project inspection for an agent resuming work. Never selects, generates, or sends a take."""

from __future__ import annotations

from collections import Counter

from .edit import verify_cut
from .ledger import PENDING
from .media import capabilities, check_asset
from .plan import Planner
from .util import StudioError, inside


def health(db, backend, *, deep=False):
    f = db.film
    planner = Planner(db, backend)
    issues = []
    actions = []

    def block(code, message, **context):
        issues.append({"code": code, "message": message, **context})

    def step(kind, **context):
        actions.append({"action": kind, **context})

    tools = capabilities("edit" if deep else "plan")
    layers = [k for k, s in f.shots.items() if s["mode"] == "layers"]
    archives = [k for k, s in f.shots.items() if "source_in" in s]
    if (archives and backend != "local") or (layers and backend in ("loop", "h3")):
        block("LOCAL_MEDIA", "导入原片和图层请在本地处理。图层也可用 sim 预演。")
        step("health", backend="local")
    if "origin" in f.data:
        from .project import verify_origin

        try:
            verify_origin(f)
        except StudioError as ex:
            block(ex.code, str(ex))
            step("restore_source", file="source-map.json")
    if layers and deep:
        support = capabilities("layers")
        if not support["ok"]:
            block("TOOLS", "图层环境不完整", missing=support["missing"])
            step("doctor", task="layers")
    if not tools["ok"]:
        block("TOOLS", "剪辑工具或滤镜不完整", missing=tools["missing"])
        step("doctor", task="edit")
    checked = 0
    for k, item in f.assets.items():
        if "file" not in item:
            continue
        try:
            path = f.media(k)
            if deep and tools["ok"]:
                check_asset(path, item["kind"])
            checked += 1
        except StudioError as ex:
            block(ex.code, str(ex), asset=k, path=item["file"])
            step("restore_source", asset=k)
    states = planner.inspect()
    pending = db.rows(
        "SELECT id,ticket,unit,state FROM tasks WHERE backend=? ORDER BY rowid", (backend,)
    )
    pending = [r for r in pending if r["state"] in PENDING]
    if pending:
        block("UNSETTLED", "先确认已有批次的状态，禁止再次提交", count=len(pending))
        for ticket in dict.fromkeys(r["ticket"] for r in pending):
            step("receive", ticket=ticket)
    recoverable = {}
    for k, state in states.items():
        if state not in ("CORRUPT", "CHANGED"):
            continue
        rows = db.rows(
            "SELECT id FROM tasks WHERE backend=? AND unit=? AND state='READY' ORDER BY rowid DESC",
            (backend, k),
        )
        bindings = {**planner.files_for(k), **{d: planner.heads[d] for d in f.parents[k]}}
        for row in rows:
            if row["id"] == planner.heads.get(k):
                continue
            candidate = db.task(row["id"])
            if planner._matches(k, bindings, candidate) and db.verified_path(candidate):
                recoverable[k] = row["id"]
                step("inspect_candidate", unit=k, take=row["id"])
                break
        if state == "CORRUPT":
            block("CORRUPT", f"{k} 已选用原片损坏或缺失", unit=k)
    todo = [k for k in f.shots if states[k] != "CURRENT"]
    latest = None
    stale = []
    for info in db.rows(
        "SELECT id FROM exports WHERE backend=? AND revision=? ORDER BY rowid DESC",
        (backend, f.revision),
    ):
        record = db.export(info["id"])
        if record["chapter"]:
            continue
        if todo or not all(planner.heads.get(k) == t for k, t in record["takes"].items()):
            stale.append(record["id"])
            continue
        if not db.post_current(record):
            stale.append(record["id"])
            continue
        try:
            verify_cut(db, record["id"])
        except StudioError as ex:
            block("EXPORT_DAMAGED", str(ex), cut=record["id"])
            step("edit", fresh=True)
            break
        latest = {
            "id": record["id"],
            "state": record["state"],
            "technical": record["technical"],
            "video": record["folder"] + "/film.mp4",
            "issues": record["issues"],
            "subtitle_lang": record.get("subtitle_lang", "original"),
            "stems": sorted(record.get("stems", {})),
        }
        if record["state"] == "HOLD":
            block("HOLD", "成片仍有缺项", cut=record["id"], issues=record["issues"])
            step("review_issues", cut=record["id"])
        break
    if not issues and not recoverable:
        if todo:
            if backend == "local":
                unit = next(k for k in f.parents if states[k] != "CURRENT")
                if unit in layers:
                    step("compose", only=[k for k in layers if k in todo])
                elif unit in archives:
                    step("restore_source", unit=unit)
                else:
                    step("ingest", unit=unit)
            elif backend in ("h3", "loop"):
                step("plan", scope="next")
            else:
                step("preview")
        elif latest:
            step("board", html=True)
        else:
            step("edit")
    status = (
        "HOLD"
        if issues
        else ("CHOOSE" if recoverable else ("PLAN" if todo else (latest["state"] if latest else "EDIT")))
    )
    cache = inside(db.root, ".h3/conform")
    sizes = [p.stat().st_size for p in cache.glob("*.mkv") if p.is_file() and not p.is_symlink()]
    return {
        "ok": not issues,
        "state": status,
        "project": f.id,
        "revision": f.revision,
        "backend": backend,
        "assets_present": checked,
        "languages": ["original", *f.data.get("translations", {})],
        "effects": len(f.data.get("effects", [])),
        "layers": len(layers),
        "archive_shots": len(archives),
        "checked_media": deep and tools["ok"],
        "counts": dict(Counter(states.values())),
        "shots_total": len(f.shots),
        "shots_pending": todo,
        "outstanding": pending,
        "candidates": recoverable,
        "current_cut": latest,
        "stale_recent_cuts": stale,
        "issues": issues,
        "actions": actions,
        "cache": {"files": len(sizes), "bytes": sum(sizes)},
        "submitted": 0,
    }
