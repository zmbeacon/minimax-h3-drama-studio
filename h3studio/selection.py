"""Review and atomically adopt related candidates. Never schedules or removes a take."""

from __future__ import annotations

from .film import Film
from .ledger import PENDING
from .plan import Planner
from .util import fingerprint, loads, require


def _targets(db, backend, takes, ticket, undo):
    require(
        sum(x is not None for x in (takes, ticket, undo)) == 1,
        "SCOPE",
        "选择候选列表、批次或撤销记录之一",
    )
    current = db.heads(backend)
    if ticket:
        t = db.ticket(ticket)
        require(t["backend"] == backend, "WRONG_CHANNEL", "请指定批次原本所在的轨道")
        takes = [job["id"] for job in t["jobs"]]
    if undo is not None:
        rows = db.rows("SELECT payload FROM events WHERE seq=? AND action='adopt'", (undo,))
        require(rows, "NO_SELECTION", "这不是一个成组选镜记录")
        event = loads(rows[0]["payload"])
        require(event["backend"] == backend, "WRONG_CHANNEL", "不能跨轨撤销")
        require(
            all(current.get(c["unit"]) == c["to"] for c in event["changes"]),
            "SELECTION_CHANGED",
            "之后已改选，不覆盖新决定",
        )
        takes = [c["from"] for c in event["changes"]]
    require(takes and len(takes) == len(set(takes)), "SCOPE", "请给出非空且不重复的候选 ID")
    wanted = {}
    for tid in takes:
        row = db.task(tid)
        unit = row["unit"]
        require(
            row["backend"] == backend and unit in db.film.parents,
            "WRONG_CHANNEL",
            "候选与工程或轨道不符",
        )
        require(unit not in wanted, "DUPLICATE_UNIT", f"{unit} 只能选一个候选")
        require(row["state"] == "READY", "NOT_READY", f"{unit} 尚未通过技术检查")
        require(db.verified_path(row), "CORRUPT", f"{unit} 候选文件校验失败")
        require(unit in current, "MISSING", f"{unit} 没有可回退的原始选择")
        wanted[unit] = tid
    return wanted


def propose(db, backend, *, takes=None, ticket=None, undo=None):
    f = db.film
    require(f.revision == Film.load(db.root).revision, "PLAN_CHANGED", "剧本已经修改，请重新载入")
    proposal = Planner(db, backend)
    wanted = _targets(db, backend, takes, ticket, undo)
    original = dict(proposal.heads)
    changes = [
        {"unit": k, "from": original[k], "to": wanted[k]}
        for k in f.parents
        if k in wanted and wanted[k] != original[k]
    ]
    require(changes, "NO_CHANGE", "这些候选已在使用")
    changed = [x["unit"] for x in changes]
    downstream = f.affected(changed)
    involved = set(changed + downstream)
    active = [
        r["id"]
        for r in db.rows("SELECT unit,state,id FROM tasks WHERE backend=?", (backend,))
        if r["unit"] in involved and r["state"] in PENDING
    ]
    require(not active, "UNSETTLED", "涉及未结算任务，请先核对回执", tasks=active)
    # All checks happen against one proposed dependency graph, independent of caller order.
    proposal.heads.update(wanted)
    states = proposal.inspect(involved | set(wanted))
    blocked = {k: states[k] for k in wanted if states[k] != "CURRENT"}
    require(not blocked, "STALE", "候选基于其他剧本或上游版本，请连同正确依赖一起选用", units=blocked)
    affected = [k for k in downstream if k in original and states[k] != "CURRENT"]
    cuts = []
    for row in db.rows("SELECT id FROM exports WHERE backend=? AND revision=?", (backend, f.revision)):
        record = db.export(row["id"])
        if all(original.get(k) == v for k, v in record["takes"].items()) and involved.intersection(
            record["takes"]
        ):
            cuts.append(row["id"])
    body = {
        "project": f.id,
        "revision": f.revision,
        "backend": backend,
        "epoch": db.events_count(),
        "ticket": ticket,
        "undo": undo,
        "changes": changes,
        "needs_review": affected,
        "review_cuts": cuts,
        "submitted": 0,
    }
    return {**body, "approval": fingerprint(body), "applied": False}


def adopt(db, backend, *, takes=None, ticket=None, undo=None, apply=None, reason="editor choice"):
    plan = propose(db, backend, takes=takes, ticket=ticket, undo=undo)
    if apply is None:
        return plan
    require(plan["approval"] == apply, "APPROVAL", "候选、版本或工程状态已变，重新核对选镜计划")
    require(0 < len(reason.strip()) <= 1000, "REASON", "请简要记录本次选镜原因")
    with db.db:
        require(
            db.events_count() == plan["epoch"] and Film.load(db.root).revision == plan["revision"],
            "PLAN_CHANGED",
            "工程已有更新",
        )
        for c in plan["changes"]:
            updated = db.db.execute(
                "UPDATE heads SET task=? WHERE backend=? AND unit=? AND task=?",
                (c["to"], backend, c["unit"], c["from"]),
            )
            require(updated.rowcount == 1, "SELECTION_CHANGED", f"{c['unit']} 选用版本已变化，整组撤回")
        db.event("adopt", {k: v for k, v in plan.items() if k != "applied"} | {"reason": reason})
        seq = db.events_count()
    return {**plan, "applied": True, "event": seq}
