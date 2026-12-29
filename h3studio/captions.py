"""Readable CJK/Latin lines and exact cue windows for multiple aspect ratios."""

from __future__ import annotations

import math
import re
import unicodedata as ud

from . import FPS

STOP = "。！？!?…"
PAUSE = "，、：；,:;—"
OPEN = "“‘《【「『（(["
CLOSE = "”’》】」』）)]" + STOP + PAUSE + "."


def measure(text):
    return sum(0 if ud.combining(c) else 2 if ud.east_asian_width(c) in ("W", "F") else 1 for c in text)


def _break_cost(text, i):
    if i == len(text):
        return 0
    a, b = text[i - 1], text[i]
    if b in CLOSE or a in OPEN or ud.combining(b) or "\u200d" in (a, b):
        return 1500
    if a in STOP:
        return -120
    if a in PAUSE or a in ". " or b == " ":
        return -80
    if a.isascii() and b.isascii() and a.isalnum() and b.isalnum():
        return 550
    return 0


def _wrap(text, limit):
    """Minimize line count first, then prefer similar widths and natural punctuation."""
    n = len(text)
    if measure(text) <= limit:
        return [text]
    target = measure(text) / math.ceil(measure(text) / limit)
    best = [(math.inf, 0)] * n + [(0, 0)]
    for start in range(n - 1, -1, -1):
        width = 0
        for end in range(start + 1, n + 1):
            width += measure(text[end - 1])
            if width > limit:
                break
            cost = 600 + (width - target) ** 2 + _break_cost(text, end) + best[end][0]
            if width < min(target / 3, 6):
                cost += 280
            if cost < best[start][0]:
                best[start] = (cost, end)
    result = []
    i = 0
    while i < n:
        j = best[i][1]
        if j <= i:
            j = i + 1
        if line := text[i:j].strip():
            result.append(line)
        i = j
    return result


def wrap_lines(text, limit):
    return [
        line for part in text.splitlines() if (s := " ".join(part.split())) for line in _wrap(s, limit)
    ]


def style(size):
    w, h = size
    if h > w:
        return {"limit": 26, "font": 12, "bottom": 35}
    if w == h:
        return {"limit": 36, "font": 15, "bottom": 31}
    return {"limit": 50, "font": 18, "bottom": 30}


def arrange(cues, size, max_cps):
    """Multiple screenfuls never extend the authored or measured timing interval."""
    output = []
    issues = []
    options = style(size)
    for cue in cues:
        lines = wrap_lines(cue["text"], options["limit"])
        n = len(lines)
        if n == 3 and sum(measure(x) for x in lines) > options["limit"] * 2:
            lead = 1 if measure(lines[0]) > measure(lines[-1]) else 2
            pages = ["\n".join(lines[:lead]), "\n".join(lines[lead:])]
        else:
            pages = ["\n".join(lines[i : i + 2]) for i in range(0, n, 2)]
        duration = cue["end"] - cue["start"]
        if len(pages) > duration:
            pages = ["\n".join(lines)]
            issues.append("UNKNOWN_CAPTION_FIT_" + cue["shot"])
        weights = [max(1, measure(p.replace("\n", ""))) for p in pages]
        total = sum(weights)
        start = cue["start"]
        passed = 0
        for i, page in enumerate(pages):
            passed += weights[i]
            end = cue["start"] + round(duration * passed / total)
            end = max(start + 1, min(end, cue["end"] - (len(pages) - 1 - i)))
            out = {**cue, "text": page, "start": start, "end": end}
            if len(pages) > 1:
                out.update(page=i + 1, pages=len(pages), boundary="proportional")
            output.append(out)
            units = measure(re.sub(r"[\W_]+", "", page))
            if units * FPS > 2 * max_cps * (end - start) or (len(pages) > 1 and end - start < FPS // 2):
                issues.append("UNKNOWN_CAPTION_SPEED_" + cue["shot"])
            start = end
    return output, sorted(set(issues)), options
