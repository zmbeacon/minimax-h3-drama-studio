"""Separate useful screen time from raw generation and reviewer-approved delivery."""

from __future__ import annotations

from . import FPS
from .plan import Planner
from .util import digest, inside, loads, read_json


def report(db, backend):
    p = Planner(db, backend)
    states = p.inspect()
    usage = db.usage(backend)
    film = db.film
    current = {k for k in film.shots if states[k] == "CURRENT"}
    approved = set()
    deliveries = []
    failures = []
    hashes = {}
    for row in db.rows("SELECT payload FROM events WHERE action='delivery' ORDER BY rowid DESC"):
        event = loads(row["payload"])
        cut = db.export(event["cut"])
        if cut["backend"] != backend or cut["simulation"] or cut["revision"] != film.revision:
            continue
        if not all(
            k in current and p.heads[k] == t for k, t in cut["takes"].items()
        ) or not db.post_current(cut, hashes):
            continue
        folder = inside(db.root, "deliveries/" + cut["id"])
        signed = inside(folder, "acceptance.json")
        valid = (
            signed.is_file()
            and event.get("evidence_sha") == digest(signed)
            and event["video_sha"] == cut["files"]["film.mp4"]
            and all(
                (path := inside(folder, n)).is_file() and digest(path) == sha
                for n, sha in cut["files"].items()
            )
        )
        if valid:
            proof = read_json(signed)
            valid = proof.get("cut") == cut and proof.get("reviewer") == event["reviewer"]
        if not valid:
            failures.append(cut["id"])
            continue
        deliveries.append(cut["id"])
        approved.update(cut["takes"])

    def useful(keys):
        # Overlap is attributed to the incoming shot, never counted twice.
        return round(
            sum(film.shots[k]["frames"] - film.shots[k].get("overlap", 0) for k in keys) / FPS, 3
        )

    raw = 0
    filmed = {}
    for r in db.rows(
        "SELECT unit,state,report FROM tasks WHERE backend=? AND state!='CANCELLED'", (backend,)
    ):
        key = r["unit"]
        filmed[key] = filmed.get(key, 0) + 1
        if r["state"] == "READY" and r["report"]:
            info = loads(r["report"]).get("media", {})
            if info.get("frames", 0) > 1:
                raw += info["frames"]
    accepted = useful(approved)
    cu = usage.get("budget_basis_cu") if backend == "h3" else None
    return {
        "ok": not failures,
        "backend": backend,
        "simulated": backend in ("sim", "loop"),
        "target_s": round(film.frames / FPS, 3),
        "selected_s": useful(current),
        "ready_raw_s": round(raw / FPS, 3),
        "accepted_s": accepted,
        "accepted_shots": len(approved),
        "verified_deliveries": deliveries,
        "damaged_deliveries": failures,
        "remaining_shots": [k for k in film.shots if k not in current],
        "additional_attempts": sum(n - 1 for n in filmed.values()),
        "usage": usage,
        "accepted_s_per_estimated_cu": round(accepted / cu, 3)
        if cu and not usage["held_sessions"]
        else None,
    }
