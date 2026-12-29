"""A rolling, one-batch lookahead. Selection of the next scope never submits work."""

from __future__ import annotations

from .plan import predicted_s
from .util import StudioError, require


def _forecast(planner, stages):
    f = planner.film
    wall = min(1800, f.policy["max_gpu_seconds"])
    cap = f.policy["max_shots_per_batch"]
    seconds = 0
    batches = 0
    impossible = []
    for stage in stages:
        current = 0
        count = 0
        for unit in stage:
            estimate = predicted_s(planner.db, f.compiled(unit), planner.backend)
            if estimate + 120 > wall:
                impossible.append(unit)
            if not count or count >= cap or current + estimate > wall:
                batches += 1
                seconds += 120
                current = 120
                count = 0
            current += estimate
            seconds += estimate
            count += 1
    rate = f.policy.get("cu_per_hour")
    usage = planner.db.usage(planner.backend)
    estimated = seconds * rate / 3600 if rate else None
    prior = usage.get("budget_basis_cu")
    return {
        "estimated_batches": batches,
        "estimated_s": seconds,
        "estimated_cu": round(estimated, 4) if rate else None,
        "can_fit_project_estimate": (prior + estimated <= f.policy["max_project_cu"]) if rate else None,
        "oversized": impossible,
        "includes_held": bool(usage.get("held_sessions")),
        "note": "按当前参数与启动余量估算。未计未来返工。已保留任务需先回收，不能据此推定余额。",
    }


def next_batch(planner, chapter=None):
    """Maximal executable prefix of the current stage. Never use a new seed to hide an error."""
    require(planner.backend in ("loop", "h3"), "BACKEND", "批次建议用于 loop 或 h3 轨道")
    f = planner.film
    wanted = set(f.scope(chapter))
    generated = set(f.generated)
    for k in reversed(f.parents):
        if k in wanted:
            wanted.update(d for d in f.parents[k] if d in generated)
    states = planner.inspect(wanted)
    pending = [k for k in f.parents if k in wanted and states[k] != "CURRENT"]
    assets = [k for k in pending if k in generated]
    shots = [k for k in pending if k not in generated]
    stage = assets or shots
    phase = "design" if assets else "shots" if shots else "complete"
    plan = None
    halt = None
    if not stage:
        plan = planner.plan(chapter=chapter)
    for n in range(1, len(stage) + 1):
        if n > f.policy["max_shots_per_batch"]:
            halt = "BATCH_LIMIT"
            break
        try:
            plan = planner.plan(only=stage[:n])
        except StudioError as ex:
            # If the first job is blocked, preserve its exact remedy, including an available candidate.
            if plan is None or ex.code not in (
                "WALL_LIMIT",
                "CU_LIMIT",
                "NEEDS_INPUT",
                "CHOOSE_AVAILABLE",
                "UNSETTLED",
                "RETRY_LIMIT",
                "MISSING_ASSET",
            ):
                raise
            halt = ex.code
            break
    n = len(plan["jobs"])
    advisory = {
        "phase": phase,
        "chapter": chapter,
        "remaining_before": len(pending),
        "remaining_after_success": len(pending) - n,
        "units": [j["unit"] for j in plan["jobs"]],
        "boundary": halt or ("REVIEW_DESIGN" if assets and shots else "END"),
        "forecast": _forecast(planner, [assets, shots]),
        "submitted": 0,
    }
    return plan, advisory
