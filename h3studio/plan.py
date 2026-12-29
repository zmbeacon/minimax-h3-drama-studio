"""Compute what needs work and what MUST stay untouched. Planning never submits work."""

from __future__ import annotations

import math
import statistics

from .film import Film, source_end
from .h3 import MODEL_LOCK, requirements
from .ledger import PENDING, Ledger
from .util import StudioError, digest, fingerprint, loads, require

BACKENDS = ("sim", "loop", "local", "h3")
# An explicit adapter revision invalidates raw renders only when its output contract changes.
PROFILE = {"sim": "slate/1", "loop": "loop/1", "local": "ingest/1", "h3": "h3/core-1"}
DEFAULT_ESTIMATES = {"image": 180, "draft": 155, "standard": 330}


def camera_for(film, unit, backend):
    camera = film.compiled(unit)
    require(
        backend == "local" or "source_in" not in film.shots.get(unit, {}),
        "SOURCE_BACKEND",
        "已导入的原片只允许在 local 轨道上重剪，请使用 edit --backend local",
    )
    require(
        camera.get("mode") != "layers" or backend in ("local", "sim"),
        "LAYER_BACKEND",
        "图层镜头只能在本机合成，使用 compose",
    )
    if backend == "local" and unit in film.shots:
        s = film.shots[unit]
        if "source_in" in s:
            return {
                "type": "video",
                "mode": "archive",
                "seed": 0,
                "source_in": s["source_in"],
                "source": film.data["origin"]["sha256"],
                "length": s["source_frames"],
                "refs": [],
                "mute": True,
            }
        camera["length"] = source_end(s)
    if backend in ("sim", "loop") and film.id != "last_ferry" and camera.get("mode") != "layers":
        from .blocking import stage_for

        node = film.node(unit)
        camera["slate"] = node.get("beat", node.get("name", ""))
        camera["framing"] = node.get("size", node.get("kind", "medium"))
        camera["stage"] = stage_for(film, unit)
    return camera


def recipe(film, unit, backend, inputs, *, legacy=False):
    camera = camera_for(film, unit, backend)
    if legacy:
        camera.pop("stage", None)
    return fingerprint(
        {
            "adapter": PROFILE[backend],
            "model_lock": MODEL_LOCK if backend in ("h3", "loop") else None,
            "unit": unit,
            "project": film.id,
            "camera": camera,
            "bindings": inputs,
        }
    )


def ref_files(film, unit):
    return {a: digest(film.media(a)) for a in film.refs(unit) if "file" in film.assets[a]}


def predicted_s(db, spec, backend):
    """Conservative planning hints, never a metered bill."""
    if backend in ("sim", "local"):
        return 0
    kind = spec.get("quality", "image")
    lengths = []
    for r in db.rows(
        "SELECT cost,spec FROM tasks WHERE backend='h3' AND state='READY' AND cost>0 ORDER BY rowid DESC LIMIT 80"
    ):
        cam = loads(r["spec"])["camera"]
        if cam.get("quality", "image") == kind:
            lengths.append(r["cost"] * 124 / max(cam.get("length", 124), 1))
    base = DEFAULT_ESTIMATES[kind]
    if len(lengths) >= 5:
        base = max(base, statistics.median(lengths) * 1.35)
    return math.ceil(base * max(1, spec.get("length", 124) / 124))


class Planner:
    def __init__(self, db: Ledger, backend="sim"):
        require(backend in BACKENDS, "BACKEND", f"不支持 {backend}")
        self.db = db
        self.film = db.film
        self.backend = backend
        self.heads = db.heads(backend)
        self.valid = {}
        self.files = {}

    def files_for(self, k):
        if k not in self.files:
            self.files[k] = ref_files(self.film, k)
        return self.files[k]

    def _matches(self, unit, bindings, row):
        # An intact 2.0 rehearsal remains editable. An explicit new candidate uses the new board.
        legacy = self.backend in ("sim", "loop") and "stage" not in row["spec"]["camera"]
        return row["source_key"] == recipe(self.film, unit, self.backend, bindings, legacy=legacy)

    def inspect(self, target=None):
        """The identity of each input take matters. A downstream take cannot outlive its references."""
        wanted = set(self.film.parents if target is None else target)
        for k in reversed(self.film.parents):
            if k in wanted:
                wanted.update(self.film.parents[k])
        for k in self.film.parents:
            if k not in wanted or k in self.valid:
                continue
            prev = self.heads.get(k)
            deps = self.film.parents[k]
            if any(self.valid.get(d) != "CURRENT" for d in deps):
                self.valid[k] = "UPSTREAM" if prev else "MISSING"
            elif not prev:
                self.valid[k] = "MISSING"
            else:
                try:
                    bindings = {**self.files_for(k), **{a: self.heads[a] for a in deps}}
                except StudioError as ex:
                    if ex.code != "MISSING_ASSET":
                        raise
                    self.valid[k] = "MISSING_INPUT"
                    continue
                row = self.db.task(prev)
                if not self._matches(k, bindings, row):
                    self.valid[k] = "CHANGED"
                elif not self.db.verified_path(row):
                    self.valid[k] = "CORRUPT"
                else:
                    self.valid[k] = "CURRENT"
        return self.valid

    def status(self):
        self.inspect()
        exports = self.db.rows(
            "SELECT id,state,folder FROM exports WHERE backend=? ORDER BY rowid", (self.backend,)
        )
        verified = {}
        for row in exports:
            record = self.db.export(row["id"])
            row["inputs_current"] = (
                record["revision"] == self.film.revision
                and all(
                    self.valid.get(k) == "CURRENT" and self.heads.get(k) == v
                    for k, v in record["takes"].items()
                )
                and self.db.post_current(record, verified)
            )
        return {
            "backend": self.backend,
            "units": self.valid,
            "selected": self.heads,
            "usage": self.db.usage(self.backend),
            "candidates": self.db.rows(
                "SELECT unit,id,state,reason FROM tasks WHERE backend=? AND id NOT IN (SELECT task FROM heads) ORDER BY rowid",
                (self.backend,),
            ),
            "exports": exports,
        }

    def choose(self, take, reason="editor choice"):
        task = self.db.task(take)
        key = task["unit"]
        require(
            task["backend"] == self.backend and key in self.film.parents,
            "WRONG_CHANNEL",
            "拍摄记录与项目不符",
        )
        deps = self.film.parents[key]
        self.inspect(deps)
        require(all(self.valid[d] == "CURRENT" for d in deps), "STALE", "请先采用正确的上游版本")
        bindings = {**self.files_for(key), **{a: self.heads[a] for a in deps}}
        require(self._matches(key, bindings, task), "STALE", "该版本属于其他剧本或上游镜头，不能混用")
        require(self.db.verified_path(task), "CORRUPT", "候选文件缺失或内容损坏")
        old = self.db.select(take, reason)
        self.heads[key] = take
        self.valid.clear()
        self.inspect()
        return {
            "previous": old,
            "selected": take,
            "needs_review": [k for k in self.film.affected([key]) if self.valid[k] != "CURRENT"],
        }

    def plan(self, *, only=None, redo=None, chapter=None, casting=False):
        f = self.film
        require(
            sum(x is not None for x in (only, redo, chapter)) + int(casting) <= 1,
            "SCOPE",
            "限定范围只能选择一种",
        )
        exact = redo if redo is not None else only
        if exact is not None:
            require(
                isinstance(exact, list) and exact and len(set(exact)) == len(exact),
                "SCOPE",
                "请指定不重复的镜号",
            )
            require(set(exact) <= f.parents.keys(), "UNKNOWN_UNIT", "包含不存在的镜号或生成素材")
            wanted = set(exact)
        elif casting:
            wanted = set(f.generated)
        else:
            wanted = set(f.scope(chapter))
            for k in reversed(f.parents):
                if k in wanted:
                    wanted.update(a for a in f.parents[k] if a in f.generated)
        self.inspect(wanted)
        epoch = self.db.events_count()
        skip = []
        jobs = []
        pending = {}
        units = []
        for key, deps in f.parents.items():
            if key not in wanted:
                continue
            units.append(key)
            bindings = dict(self.files_for(key))
            for d in deps:
                if d in pending:
                    bindings[d] = pending[d]
                else:
                    require(
                        self.valid.get(d) == "CURRENT",
                        "NEEDS_INPUT",
                        f"{key} 缺可用的 {d}。请先单独处理依赖，本次不会扩大任务范围",
                    )
                    bindings[d] = self.heads[d]
            source = recipe(f, key, self.backend, bindings)
            if self.valid[key] == "CURRENT" and redo is None and not any(d in pending for d in deps):
                skip.append(key)
                continue
            rows = self.db.rows(
                "SELECT id,state,source_key FROM tasks WHERE unit=? AND backend=? ORDER BY rowid DESC",
                (key, self.backend),
            )
            active = [r["id"] for r in rows if r["state"] in PENDING]
            require(not active, "UNSETTLED", f"{key} 有未核对的任务，禁止重发", tasks=active)
            matching = [r for r in rows if r["source_key"] == source]
            failures = 0
            succeeded = False
            for r in matching:
                if r["state"] == "READY":
                    succeeded = True
                    if redo is None and self.db.verified_path(self.db.task(r["id"])):
                        require(
                            False,
                            "CHOOSE_AVAILABLE",
                            f"已有匹配的素材，请先采用 {r['id']}",
                            take=r["id"],
                        )
                    if redo is not None:
                        break
                    continue
                if not succeeded and r["state"] in ("FAILED", "REJECTED", "LOST"):
                    failures += 1
            if redo is None and self.backend in ("sim", "loop") and rows:
                legacy = recipe(f, key, self.backend, bindings, legacy=True)
                for old in rows:
                    if (
                        old["state"] == "READY"
                        and old["source_key"] == legacy
                        and legacy != source
                        and self.db.verified_path(self.db.task(old["id"]))
                    ):
                        require(
                            False, "CHOOSE_AVAILABLE", f"可以恢复 2.0 预演 {old['id']}", take=old["id"]
                        )
            require(
                failures <= f.policy["retries"],
                "RETRY_LIMIT",
                f"{key} 已达重试上限，请修改分镜或更换方案",
            )
            camera = camera_for(f, key, self.backend)
            variation = sum(r["state"] != "CANCELLED" for r in matching)
            if variation:
                camera["seed"] = int(fingerprint([camera["seed"], variation])[:12], 16)
            tid = "t" + fingerprint([self.backend, epoch, f.revision, source, key, variation])[:22]
            pending[key] = tid
            jobs.append(
                {
                    "unit": key,
                    "id": tid,
                    "key": source,
                    "inputs": bindings,
                    "camera": camera,
                    "variation": variation,
                    "take_number": 1 + sum(r["state"] != "CANCELLED" for r in rows),
                    "estimate_s": predicted_s(self.db, camera, self.backend),
                }
            )
        if self.backend in ("h3", "loop"):
            require(
                len(jobs) <= f.policy["max_shots_per_batch"],
                "BATCH_LIMIT",
                "批量过大，请指定章节或明确的镜号列表",
            )
            if self.backend == "h3":
                require(
                    not ({j["camera"]["type"] for j in jobs} == {"image", "video"}),
                    "CAST_FIRST",
                    "请先单独生成并审核定妆素材，然后再拍镜头",
                )
        usage = self.db.usage(self.backend)
        est = sum(j["estimate_s"] for j in jobs)
        rate = f.policy.get("cu_per_hour")
        # A setup margin accounts for loading, never assume a runtime is already warm.
        total = est + (120 if est else 0)
        before = usage["reserved_s"] + usage["observed_s"] + usage["uncertain_s"]
        wall = min(1800, f.policy["max_gpu_seconds"])
        prior_cu = usage.get("budget_basis_cu")
        remaining = None
        if rate and prior_cu is not None:
            remaining = max(0, math.floor((f.policy["max_project_cu"] - prior_cu) * 3600 / rate + 1e-8))
        quote = {
            "jobs_s": est,
            "with_setup_s": total,
            "cu": round(total * rate / 3600, 4) if rate else None,
            "prior_job_s": before,
            "prior_session_s": usage.get("budget_basis_s", 0),
            "prior_budget_cu": prior_cu,
            "cu_per_hour": rate,
            "wall_limit_s": min(wall, remaining) if remaining is not None else wall,
            "simulated": self.backend != "h3",
        }
        require(
            total <= wall,
            "WALL_LIMIT",
            "预计超过本批次时限，请缩小范围",
            estimate=quote,
        )
        if remaining is not None and total:
            require(
                total <= remaining,
                "CU_LIMIT",
                "预计累计用量超过项目上限",
                estimate=quote,
            )
        post_sources = {}
        videos = [f.shots[j["unit"]] for j in jobs if j["unit"] in f.shots]
        if videos and self.backend in ("h3", "loop"):
            needed = {item["asset"] for item in f.tracks.values()}
            targets = {s["id"] for s in videos}
            needed.update(e["asset"] for e in f.data.get("effects", []) if e["shot"] in targets)
            needed.update(s["speech"]["asset"] for s in videos if "asset" in s["speech"])
            post_sources = {k: digest(f.media(k)) for k in sorted(needed)}
        data = {
            "project": f.id,
            "revision": f.revision,
            "backend": self.backend,
            "epoch": epoch,
            "request": {"only": only, "redo": redo, "chapter": chapter, "casting": casting},
            "scope": units,
            "jobs": jobs,
            "skipped": skip,
            "affected": f.affected(pending),
            "estimate": quote,
            "warnings": f.warnings,
            "model_lock": MODEL_LOCK if self.backend in ("h3", "loop") else None,
            "models": requirements(jobs) if self.backend in ("h3", "loop") else {},
            "post_sources": post_sources,
        }
        return {**data, "approval": fingerprint(data)}


def confirm(db, plan, approval):
    require(approval == plan["approval"], "APPROVAL", "请先核对计划和预算，使用当前计划完整确认码")
    current = Film.load(db.root)
    require(current.revision == plan["revision"], "PLAN_CHANGED", "剧本已改变")
    rerun = Planner(db, plan["backend"]).plan(**plan["request"])
    require(rerun == plan, "PLAN_CHANGED", "内容或任务状态已变化，请重新规划")
