"""Read-only capacity scenarios. No account lookups, environment setup, or GPU calls."""

from __future__ import annotations

import math
from importlib import resources

from .h3 import WEIGHTS, requirements
from .util import loads, require
from .worker import cache_report

MIB = 1024**2
GIB = 1024**3
RESERVE = 3 * GIB
SIZES = loads(resources.files("h3studio").joinpath("resources/h3.sizes.json").read_bytes())


def _positive(value, field, zero=False):
    if value is not None:
        require(
            math.isfinite(value)
            and (value >= 0 if zero else value > 0)
            and value <= 1e9
            and (value == 0 or value >= 1e-6),
            "SCENARIO",
            f"{field} 数值无效",
        )


def model_bytes(models):
    total = 0
    for key in models:
        ref = SIZES.get(key)
        require(
            ref and ref["sha256"] == WEIGHTS[key]["sha256"] and ref["bytes"] > 0,
            "CATALOGUE",
            f"缺少匹配 {key} 当前校验值的文件体积记录",
        )
        total += ref["bytes"]
    return total


def preflight(
    plan,
    *,
    cache=None,
    verify=False,
    read_mib_s=None,
    setup_s=120,
    free_gib=None,
    cu_per_hour=None,
    available_cu=None,
):
    """Include per-batch reads from persistent storage, even for an existing cache."""
    require(plan["backend"] == "h3", "BACKEND", "只有 H3 任务计划需要估算临时容量")
    _positive(read_mib_s, "read-mib-s")
    _positive(setup_s, "setup-s", True)
    _positive(free_gib, "free-gib", True)
    _positive(cu_per_hour, "cu-per-hour")
    _positive(available_cu, "available-cu", True)
    quote = plan["estimate"]
    rate = cu_per_hour if cu_per_hour is not None else quote.get("cu_per_hour")
    require(available_cu is None or rate, "SCENARIO", "给出可用 CU 时需要同时提供适用的每小时 CU 费率")
    models = plan["models"]
    total = model_bytes(models)
    local = cache_report(models, cache, verify=verify)
    entries = {}
    blocked = []
    unknown = []
    jobs = plan["jobs"]
    for key, v in local["models"].items():
        state = v["state"]
        if state in ("PRESENT", "VERIFIED") and v["bytes"] != SIZES[key]["bytes"]:
            state = "WRONG_SIZE"
        entries[key] = {
            "bytes": SIZES[key]["bytes"],
            "local_bytes": v["bytes"],
            "state": state,
            "path": v["path"],
            "revision": SIZES[key]["revision"],
        }
        if state in ("WRONG_SIZE", "MISSING", "EMPTY", "MISMATCH"):
            blocked.append("CACHE_" + state + "_" + key)
    wall = quote["wall_limit_s"]
    if available_cu is not None:
        wall = min(wall, math.floor(available_cu * 3600 / rate + 1e-8))
    fixed = math.ceil(setup_s) if jobs else 0
    slot = wall - quote["jobs_s"] - fixed
    disk = total + RESERVE if jobs else 0
    stage = math.ceil(total / (read_mib_s * MIB)) if total and read_mib_s else None if total else 0
    projected = quote["jobs_s"] + fixed + stage if stage is not None else None
    if jobs:
        if not local["verified"] and not blocked:
            unknown.append("CACHE_UNVERIFIED")
        if free_gib is None:
            unknown.append("VM_DISK_UNKNOWN")
        elif free_gib * GIB < disk:
            blocked.append("VM_DISK")
        if stage is None:
            unknown.append("COPY_RATE_UNKNOWN")
        if slot <= 0 or projected is not None and projected > wall:
            blocked.append("TIME_OR_CU")
        if not rate:
            unknown.append("CU_RATE_UNKNOWN")
        if available_cu is None:
            unknown.append("BALANCE_UNKNOWN")
    prefix = None
    if read_mib_s and jobs:
        prefix = []
        duration = fixed
        for i, job in enumerate(jobs, 1):
            duration += job["estimate_s"]
            keys = requirements(jobs[:i])
            n = model_bytes(keys)
            if (
                duration + math.ceil(n / (read_mib_s * MIB)) > wall
                or free_gib is not None
                and n + RESERVE > free_gib * GIB
            ):
                break
            prefix.append(job["unit"])
    return {
        "ok": not blocked,
        "state": "NO_WORK"
        if not jobs
        else "BLOCKED"
        if blocked
        else "ESTIMATE_ONLY"
        if unknown
        else "WITHIN_ESTIMATE",
        "project": plan["project"],
        "units": [j["unit"] for j in jobs],
        "models": entries,
        "model_bytes": total,
        "required_free_bytes_after_provision": disk,
        "input_free_gib": free_gib,
        "input_read_mib_s": read_mib_s,
        "minimum_read_mib_s": math.ceil(total / MIB / slot * 100) / 100 if total and slot > 0 else None,
        "copy_s": stage,
        "other_setup_s": fixed,
        "jobs_s": quote["jobs_s"],
        "wall_s": wall,
        "projected_s": projected,
        "margin_s": wall - projected if projected is not None else None,
        "rate_cu_per_hour": rate,
        "input_available_cu": available_cu,
        "projected_cu": round(projected * rate / 3600, 5) if rate and projected is not None else None,
        "time_disk_prefix": prefix,
        "blocked": blocked,
        "unknown": unknown,
        "verified_cache": local["verified"],
        "gpu": False,
        "network": False,
        "submitted": 0,
        "note": "仅估算本批的模型暂存、时间和额度。无法核验订阅权益、真实计费、可用显卡或显存适配。时间和磁盘范围内的前缀仍需另行核对与规划。",
    }
