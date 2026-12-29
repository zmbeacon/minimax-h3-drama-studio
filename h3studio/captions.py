"""Readable CJK/Latin lines and exact cue windows for multiple aspect ratios."""

from __future__ import annotations

import math
import re
import unicodedata as ud

from . import FPS
from .timeline import cues, srt, vtt
from .util import put_text, require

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


def check_language(film, language):
    require(
        language == "original" or language in film.data.get("translations", {}),
        "LANGUAGE",
        "项目没有该语言字幕",
        available=["original", *film.data.get("translations", {})],
    )


def burn_copy(folder, subtitles, font):
    if not font and any(re.search(r"[\u4e00-\u9fff]", c["text"]) for c in subtitles):
        from .util import StudioError

        raise StudioError("FONT", "缺少可验证的中文字体，请安装后重试或使用独立字幕")
    # No authored control tags or untrusted filenames enter the subtitle filter.
    text = srt(subtitles).replace("{", "｛").replace("}", "｝").replace("\\", "＼")
    put_text(folder / "captions.srt", text)


def burn_filter(text_style, font):
    style = (
        f"FontName={font or 'Arial'},FontSize={text_style['font']},Outline=1.25,Shadow=0.4,"
        f"MarginV={text_style['bottom']},MarginL=14,MarginR=14,Alignment=2,WrapStyle=2"
    )
    return f"subtitles=captions.srt:force_style='{style}'"


def write_tracks(film, edl, size, folder, language):
    """Share measured cue boundaries. Paginate and check reading speed per language."""
    check_language(film, language)
    source = cues(edl)
    edl["subtitle_lang"] = language
    edl["caption_tracks"] = {}
    edl["captions"] = []
    all_issues = []
    selected = []
    translations = film.data.get("translations", {})
    for name, alternatives in [("original", None), *translations.items()]:
        lines = (
            source if alternatives is None else [{**c, "text": alternatives[c["shot"]]} for c in source]
        )
        pages, issues, edl["text_style"] = arrange(lines, size, film.policy["max_edit_cps"])
        if not pages:
            continue
        if name == "original":
            all_issues.extend(issues)
        else:
            all_issues.extend(issue + "_" + name for issue in issues)
        compact = [
            {
                k: c[k]
                for k in ("shot", "start", "end", "text", "timing", "page", "pages", "boundary")
                if k in c
            }
            for c in pages
        ]
        edl["caption_tracks"][name] = {"cues": len(compact), "issues": issues}
        if language == name:
            selected = pages
            edl["captions"] = compact
        rendered = {"srt": srt(pages), "vtt": vtt(pages)}
        for suffix, text in rendered.items():
            if translations:
                put_text(folder / f"captions.{name}.{suffix}", text)
            if name == language:
                put_text(folder / f"captions.{suffix}", text)
    return selected, all_issues
