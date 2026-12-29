"""A readable Fountain subset and Chinese scene/dialogue conventions.

The host still directs the film. This importer preserves lines, speaker identity
and scene order and assigns provisional durations; it never infers verified speech.
"""

from __future__ import annotations

import math
import re

from . import FPS, SCHEMA
from .captions import measure
from .util import StudioError, fingerprint, require

SCENE = re.compile(
    r"^(?:(?:INT\.?/EXT|EXT\.?/INT|INT|EXT|EST|I/E)\.?(?=\s)|(?:内景|外景|内外景|场景)(?=[\s：:]))[\s:：]*(.+)$",
    re.I,
)
NAMED = re.compile(r"^(@?[^\s:：，。！？,!?]{1,24}(?:\s*[\(（][^\)）\n]{1,64}[\)）])?)\s*[:：]\s*(.+)$")
FORCED = re.compile(r"^(@[^:：]{1,96})[:：]\s*(.+)$")
META = re.compile(
    r"^(title|片名|author|作者|authors|credit|source|draft date|contact|copyright|notes|revision)\s*[:：]\s*(.*)$",
    re.I,
)
PAREN = re.compile(r"^[（(](.*)[）)]$")
MARK = re.compile(r"\s*[\(（](.+?)[\)）]\s*$")
VO = re.compile(r"^(?:V\.?O\.?|O\.?S\.?|O\.?C\.?|画外音|旁白|NARRATOR)$", re.I)


def _comment(m):
    return "\n" * m.group().count("\n")


def _scene(text):
    if text.startswith(".") and not text.startswith(".."):
        return text[1:].strip()
    if m := SCENE.match(text):
        return m[1].strip()
    return None


def _speaker(raw):
    raw = raw.strip().lstrip("@")
    marker = MARK.search(raw)
    name = raw[: marker.start()].strip() if marker else raw
    qualifier = marker[1].strip() if marker else ""
    offscreen = bool(VO.fullmatch(name) or VO.fullmatch(qualifier))
    return name, offscreen, ("" if VO.fullmatch(qualifier) else qualifier)


def _inline(text):
    if re.match(r"^(?:\d{1,2}[:：]\d{2}|[a-zA-Z]+://)", text):
        return None
    return FORCED.match(text) or NAMED.match(text)


def parse(source):
    source = source.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    require(
        0 < len(source.strip()) and len(source) <= 750_000, "SCRIPT", "剧本长度需要在 1 至 750000 字符内"
    )
    source = re.sub(r"\[\[.*?\]\]|/\*.*?\*/", _comment, source, flags=re.S)
    require("[[" not in source and "/*" not in source, "SCRIPT", "存在未闭合的剧本注释")
    lines = source.splitlines()
    title = None
    blocks = []
    scene = None
    i = 0
    at_header = True
    while i < len(lines):
        text = lines[i].strip()
        number = i + 1
        i += 1
        if not text:
            continue
        if at_header and (meta := META.match(text)):
            parts = [meta[2]]
            while i < len(lines) and (lines[i].startswith("   ") or lines[i].startswith("\t")):
                parts.append(lines[i].strip())
                i += 1
            if meta[1].lower() in ("title", "片名"):
                title = " ".join(parts).strip() or None
            continue
        at_header = False
        if text.startswith(("#", "=")):
            continue
        if text.startswith(">") and not text.endswith("<") or re.fullmatch(r"[A-Z ]+ TO:", text):
            continue
        heading = _scene(text)
        if heading is not None:
            require(heading and len(heading) <= 128, "SCRIPT", f"第 {number} 行场景名应为 1 至 128 字符")
            scene = {"name": heading, "events": []}
            blocks.append(scene)
            continue
        if scene is None:
            scene = {"name": "开场", "events": []}
            blocks.append(scene)
        if text.endswith("^"):
            raise StudioError(
                "SCRIPT_DUAL", f"第 {number} 行是同时对白，请分成顺序台词或导入已混音素材", line=number
            )
        force_action = text.startswith("!") or text.startswith(">") and text.endswith("<")
        inline = _inline(text) if not force_action else None
        bare = (
            text.isupper()
            and len(text) < 65
            and not text.endswith((".", "!", "?"))
            and i < len(lines)
            and bool(lines[i].strip())
        )
        name = None
        offscreen = False
        notes = []
        if inline or not force_action and (text.startswith("@") or bare):
            name, offscreen, delivery = _speaker(inline[1] if inline else text)
            require(name and len(name) <= 96, "SCRIPT", f"第 {number} 行角色名无效")
            if delivery:
                notes.append(delivery)
            body = [inline[2]] if inline else []
            if not inline:
                while i < len(lines) and (line := lines[i].strip()):
                    if line.startswith(("@", "#", "!")) or _scene(line) is not None or _inline(line):
                        break
                    if parenthetical := PAREN.fullmatch(line):
                        notes.append(parenthetical[1])
                    else:
                        body.append(line)
                    i += 1
            value = " ".join(body).strip()
            require(value, "SCRIPT_DIALOGUE", f"第 {number} 行人物 {name} 没有台词")
            require(
                len(" ".join(notes)) <= 512,
                "SCRIPT_DIRECTION",
                f"第 {number} 行表演提示请缩到 512 字以内",
            )
        else:
            value = (
                text[1:]
                if text.startswith("!")
                else (text[1:-1] if text.startswith(">") and text.endswith("<") else text)
            )
            value = value.strip()
            require(value, "SCRIPT", f"第 {number} 行缺动作描述")
        scene["events"].append(
            {
                "actor": name,
                "off": offscreen,
                "text": value,
                "direction": " ".join(notes),
                "line": number,
            }
        )
    blocks = [s for s in blocks if s["events"]]
    require(blocks, "SCRIPT", "至少需要一个动作或一行对白")
    return title, blocks


def _split(text, cap):
    """Prefer sentence and phrase boundaries. Never discard a character to fit a time slot."""
    start = 0
    while start < len(text):
        width = 0
        best = 0
        for i in range(start, len(text)):
            ch = text[i]
            width += measure(ch)
            if width > cap:
                break
            if ch in "。！？；.?!" and width > cap * 0.35:
                best = i + 1
            elif ch in "，、,; " and width > cap * 0.7:
                best = i + 1
        else:
            i = len(text)
            best = 0
        cut = best or i
        if value := text[start:cut].strip():
            yield value
        start = cut
        while start < len(text) and text[start].isspace():
            start += 1


def import_script(source, *, title=None, aspect="landscape"):
    parsed, scenes = parse(source)
    title = title or parsed or scenes[0]["name"]

    def identity(prefix, name):
        return prefix + "_" + fingerprint(name.casefold())[:12]

    data = {
        "schema": SCHEMA,
        "id": identity("story", title),
        "title": title,
        "aspect": aspect,
        "style": "Natural film lighting, coherent staging and motivated camera movement.",
        "language": "Chinese" if re.search(r"[\u3400-\u9fff]", source) else "English",
        "assets": {},
        "chapters": [],
    }
    cast = {}
    places = {}
    canonical = {}
    for scene in scenes:
        roles = places.setdefault(scene["name"].casefold(), [])
        for e in scene["events"]:
            name = e["actor"]
            if name and not VO.fullmatch(name):
                name = e["actor"] = canonical.setdefault(name.casefold(), name)
                who = identity("role", name)
                if name not in cast:
                    cast[name] = who
                    data["assets"][who] = {
                        "kind": "actor",
                        "name": name,
                        "design": f"Distinct character study for {name}. Clear silhouette, plain background, consistent clothing.",
                    }
                if not e["off"] and name not in roles:
                    roles.append(name)
    index = 0

    def add_chapter(name):
        seq = len(data["chapters"]) + 1
        require(seq <= 256, "SCRIPT_LENGTH", "超过 256 章，请分卷导入")
        item = {"id": f"C{seq:03}", "title": name, "shots": []}
        data["chapters"].append(item)
        return item

    for scene in scenes:
        location = scene["name"]
        loc = identity("place", location)
        data["assets"][loc] = {
            "kind": "location",
            "name": location,
            "design": f"Empty establishing reference of {location}. Clear spatial landmarks.",
        }
        roles = places[location.casefold()]
        require(len(roles) <= 8, "SCRIPT_CAST", f"场景 {location} 同场角色超过 8 位，请拆开调度")
        marks = {}
        for i, name in enumerate(roles):
            zone = (
                ["center"]
                if len(roles) == 1
                else ["left", "right"]
                if len(roles) == 2
                else ["left", "center", "right"]
                if len(roles) == 3
                else [f"mark {k + 1}" for k in range(len(roles))]
            )
            marks[cast[name]] = {
                "zone": zone[i],
                "facing": "camera" if len(roles) == 1 else "right" if i < len(roles) / 2 else "left",
            }
        chapter = add_chapter(location)
        for e in scene["events"]:
            name = e["actor"]
            parts = _split(e["text"], 92 if name else 340)
            for text in parts:
                index += 1
                require(index <= 1200, "SCRIPT_LENGTH", "导入超过 1200 镜。请先按章节分开导入。")
                if len(chapter["shots"]) == 240:
                    chapter = add_chapter(location + "（续）")
                lang = "Chinese" if re.search(r"[\u3400-\u9fff]", text) else "English"
                who = cast.get(name)
                if name:
                    speech = {
                        "mode": "voiceover" if e["off"] else "native",
                        "text": text,
                        "language": lang,
                        "cue_in": 8,
                    }
                    if e["off"]:
                        speech["source"] = "system"
                    if who:
                        speech["actor"] = who
                    if e["direction"]:
                        speech["delivery"] = e["direction"]
                    seconds = max(5, 1.6 + measure(text) / 7.25)
                    beat = f"{name}：{text}"
                    visual = (
                        f"The scene holds in {location}. Characters listen without speaking."
                        if e["off"]
                        else f"Follow {name} as they address the other side of the frame. A small reaction follows."
                    )
                    size = "medium" if e["off"] else "close"
                else:
                    seconds = max(5, min(12, measure(text) / 16))
                    beat = visual = text
                    speech = {"mode": "ambience"}
                    size = "wide" if not chapter["shots"] else "medium"
                chapter["shots"].append(
                    {
                        "id": f"S{index:04}",
                        "frames": math.ceil(seconds * FPS),
                        "scene": loc,
                        "mode": "reference",
                        "positions": {k: dict(v) for k, v in marks.items()},
                        "size": size,
                        "axis": "A",
                        "speech": speech,
                        "beat": beat,
                        "visual": visual,
                        "notes": f"Script line {e['line']}",
                    }
                )
    return data
