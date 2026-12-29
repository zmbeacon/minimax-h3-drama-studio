"""Opt-in CPU integration soak. Uses only generated timing cards, no network or accounts."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from h3studio import FPS
from h3studio.draft import create, draft
from h3studio.edit import edit
from h3studio.engine import local_run
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.util import require


def run(root, seconds=300):
    def progress(i, total, key):
        if i == 1 or i % 10 == 0 or i == total:
            print(f"[{i}/{total}] {key}", flush=True)

    if not root.exists():
        data = draft(
            "An observatory waits. At dawn the ocean changes colour.",
            title="Clock test",
            seconds=seconds,
        )
        data["id"] = "stress"
        for ch in data["chapters"]:
            for i, s in enumerate(ch["shots"]):
                if i + 1 == len(ch["shots"]):
                    s.update(fade_out=min(10, s["frames"] - 1))
                elif i % 5 == 0:
                    s.update(
                        transition="black" if i % 2 == 0 else "dissolve",
                        overlap=9,
                        frames=s["frames"] + 9,
                    )
                if i % 4 == 0:
                    s.update(trim=5, speed=1.15)
                s["caption"] = f"{ch['id']} / {s['id']}   Calibration"
        create(root, data)
    f = Film.load(root)
    require(f.id == "stress" and f.frames == seconds * FPS, "STRESS", "Choose a fresh stress folder")
    with Ledger(f) as db:
        started = time.monotonic()
        local_run(db, Planner(db).plan(), progress=progress)
        generated = time.monotonic()
        require(not Planner(db).plan()["jobs"], "CACHE", "Cache did not converge")
        r = edit(db, "sim", progress=progress)
        done = time.monotonic()
        old = db.heads("sim")
        redo = local_run(db, Planner(db).plan(redo=[f.scope()[1]]))
        require(db.heads("sim") == old and len(redo["rendered"]) == 1, "REDO", "Unexpected scope")
        require(
            r["ok"] and r["qc"]["media"]["frames"] == seconds * FPS,
            "STRESS",
            "Cut unavailable",
            report=r,
        )
        return {
            "frames": f.frames,
            "chapters": len(f.chapters),
            "shots": len(f.shots),
            "video": r["video"],
            "technical": r["technical"],
            "media": r["qc"]["media"],
            "cues": r["qc"]["cues"],
            "generate_s": round(generated - started, 2),
            "cut_s": round(done - generated, 2),
            "cache_repeat": 0,
            "requested_redos": 1,
            "actual_redos": len(redo["rendered"]),
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("project", type=Path)
    p.add_argument("--seconds", type=int, default=300)
    args = p.parse_args()
    print(json.dumps(run(args.project, args.seconds), indent=2))
