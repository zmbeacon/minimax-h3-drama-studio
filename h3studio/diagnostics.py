"""Locate suspicious picture edits and test actual dialogue windows on local media.

An alert is a place for a reviewer to look. Dissolves, held shots and motionless
establishing shots can all be intentional. No computer-vision quality is claimed.
"""

from __future__ import annotations

import bisect
import math
import re

from . import FPS
from .film import frames_to_time
from .media import LOCAL, ff
from .util import inside


def parse_picture(log, edl):
    clips = edl["clips"]
    starts = [c["start"] for c in clips]
    length = edl["frames"]
    boundaries = {p + d for c in clips for p in (c["start"], c["end"]) for d in range(-2, 3)}
    fades = [
        (c["end"] - max(c["fade_out"], c["overlap"]) - 2, c["end"] + 2)
        for c in clips
        if c["fade_out"] or c["overlap"]
    ]
    findings = []
    issues = []

    def add(kind, start, stop, **details):
        a = max(0, min(start, length - 1))
        b = min(length, max(a + 1, stop))
        idx = max(0, bisect.bisect_right(starts, a) - 1)
        if kind == "cut" and a in boundaries:
            return
        if kind == "black" and b - a >= length - 2 and length >= 12:
            issues.append("BLACK_PICTURE")
        elif any(lo <= a and b <= hi for lo, hi in fades):
            return
        findings.append(
            {
                "shot": clips[idx]["shot"],
                "kind": kind,
                "frame": a,
                "end": b,
                "timecode": frames_to_time(a),
                **details,
            }
        )

    def frame(s):
        return round(float(s) * FPS)

    frozen = {}
    slow = []
    exact = []
    number = r"([0-9]+(?:\.[0-9]*)?(?:e[+-]?\d+)?)"
    for line in log.splitlines():
        category = "motion" if "freezedetect@motion" in line else "still"
        if hit := re.search(r"black_start:\s*" + number + r"\s+black_end:\s*" + number, line):
            add("black", frame(hit[1]), frame(hit[2]))
        elif hit := re.search(r"freeze_start:\s*" + number, line):
            frozen[category] = frame(hit[1])
        elif hit := re.search(r"freeze_end:\s*" + number, line):
            if category in frozen:
                (slow if category == "motion" else exact).append((frozen.pop(category), frame(hit[1])))
        elif hit := re.search(
            r"lavfi\.scd\.score:\s*" + number + r",\s*lavfi\.scd\.time:\s*" + number, line
        ):
            a = frame(hit[2])
            add("cut", a, a + 1, score=float(hit[1]))
    for group, start in frozen.items():
        (slow if group == "motion" else exact).append((start, length))
    for a, b in exact:
        add("freeze", a, b)
    index = 0
    for a, b in slow:
        while index < len(exact) and exact[index][1] <= a:
            index += 1
        if index == len(exact) or exact[index][0] >= b:
            add("motion", a, b)
    findings.sort(key=lambda e: e["frame"])
    return {
        "source": "before-subtitles",
        "events": [v for v in findings if v["kind"] != "motion"],
        "observations": [v for v in findings if v["kind"] == "motion"],
        "issues": sorted(set(issues)),
        "thresholds": {
            "black_s": 0.4,
            "freeze_s": 1.35,
            "low_motion_db": -50,
            "still_db": -84,
            "scene_score": 15,
        },
    }


def scan_picture(path, edl):
    """Check the full pre-subtitle timeline. A caption should never hide a blackout."""
    width, height = edl["size"]
    shape = "320:180" if width > height else ("180:320" if width < height else "240:240")
    chain = (
        f"settb=1/{FPS},setpts=N,scale={shape},"
        "blackdetect=d=0.40:pix_th=0.07:pic_th=0.98,freezedetect@motion=n=-50dB:d=1.35,"
        "freezedetect@still=n=-84dB:d=1.35,scdet=threshold=15"
    )
    log = ff(
        [*LOCAL, "-i", path, "-an", "-vf", chain, "-f", "null", "-"],
        level="info",
        timeout=max(300, edl["frames"] // FPS),
    )
    return parse_picture(log, edl)


def scan_native(root, edl):
    results = []
    alerts = []
    if edl["backend"] in ("sim", "loop"):
        return results, alerts
    for e in edl["clips"]:
        line = e["line"]
        if line["mode"] != "native" or line["timing"] == "estimate":
            continue
        a, b = (e["in"] + line[k] - e["start"] for k in ("start", "end"))
        window = (
            f"atrim=start={a / FPS:.9f}:end={b / FPS:.9f},"
            "astats=reset=0:measure_perchannel=none:measure_overall=Peak_level+RMS_level"
        )
        log = ff(
            [*LOCAL, "-i", inside(root, e["path"]), "-vn", "-af", window, "-f", "null", "-"],
            level="info",
        )
        match = re.search(r"RMS level dB:\s*(-?inf|[-+]?\d+(?:\.\d+)?)", log)
        rms = float(match[1]) if match else None
        if rms is None:
            alerts.append("UNKNOWN_VOICE_WINDOW_" + e["shot"])
        elif not math.isfinite(rms) or rms < -55:
            alerts.append("SILENT_VOICE_WINDOW_" + e["shot"])
        results.append(
            {
                "shot": e["shot"],
                "frame": line["start"],
                "end": line["end"],
                "rms_dbfs": round(rms, 3) if rms is not None and math.isfinite(rms) else None,
                "source": line["timing"],
                "detected_energy": rms is not None and -55 <= rms < math.inf,
            }
        )
    return results, alerts
