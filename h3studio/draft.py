"""Free local planning. The host agent can refine each beat before production."""

from __future__ import annotations

import copy
import importlib.resources
import math
import re
from pathlib import Path

from . import FPS, SCHEMA
from .film import Film, duration, frames_to_time
from .util import loads, put_text, require, save, uid


def minute():
    return loads(importlib.resources.files("h3studio").joinpath("resources/minute.json").read_bytes())


def draft(idea, title=None, seconds=6, aspect="landscape"):
    """A deterministic timing scaffold. Does not pretend to be a language model."""
    idea = idea.strip()
    require(0 < len(idea) <= 32000, "IDEA", "请提供不超过 32000 字的故事")
    require(type(seconds) is int and 1 <= seconds <= 7200, "DURATION", "时长范围为 1–7200 秒")
    lines = [p.strip() for p in re.split(r"(?<=[。！？.!?])\s*|\n+", idea) if p.strip()]
    beats = [t[i : i + 450] for t in lines for i in range(0, len(t), 450)]
    n = max(1, math.ceil(seconds / 6))
    chapters = []
    for idx in range(n):
        if idx % 24 == 0:
            chapters.append(
                {"id": f"C{len(chapters) + 1:02}", "title": f"第 {len(chapters) + 1} 章", "shots": []}
            )
        start = idx * len(beats) // n
        end = (idx + 1) * len(beats) // n
        event = " ".join(beats[start : max(start + 1, end)])[:590]
        shot = {
            "id": f"S{idx + 1:03}",
            "mode": "text",
            "quality": "draft",
            "frames": (idx + 1) * seconds * FPS // n - idx * seconds * FPS // n,
            "beat": event,
            "visual": event,
            "size": ("wide", "medium", "close", "medium")[idx % 4],
            "speech": {"mode": "ambience"},
        }
        chapters[-1]["shots"].append(shot)
    return {
        "schema": SCHEMA,
        "id": uid("film_"),
        "title": title or lines[0][:32],
        "style": "Natural film light, one motivated camera movement per shot",
        "concept": idea,
        "aspect": aspect,
        "assets": {},
        "chapters": chapters,
    }


def demo():
    """Six shots, two locations, two performers, cut, dissolve, continuation and end fade."""
    positions = {
        "lin": {"zone": "console left", "facing": "right", "look": "amber raincoat"},
        "shan": {"zone": "window right", "facing": "left", "look": "dark teal uniform"},
    }
    shots = [
        {
            "id": "S01",
            "mode": "reference",
            "quality": "draft",
            "size": "wide",
            "scene": "port",
            "frames": 110,
            "beat": "晚班轮渡离岸，远处信号塔突然熄灭。",
            "visual": "A ferry eases away. The island beacon goes dark in the blue dusk.",
            "sound": "Harbour water and one low ship horn.",
            "transition": "dissolve",
            "overlap": 10,
            "speech": {"mode": "ambience"},
        },
        {
            "id": "S02",
            "mode": "reference",
            "size": "medium",
            "scene": "booth",
            "axis": "A",
            "positions": copy.deepcopy(positions),
            "frames": 108,
            "beat": "林抬眼看向窗边的老单。",
            "visual": "A technician in amber looks up from the brass switch and turns to her colleague. Blue sidelighting.",
            "sound": "Gentle rain on a steel roof.",
            "speech": {
                "mode": "native",
                "actor": "lin",
                "text": "最后一班船，还看得见吗？",
                "cue_in": 10,
                "cue_out": 99,
            },
        },
        {
            "id": "S03",
            "mode": "reference",
            "size": "close",
            "scene": "booth",
            "axis": "A",
            "positions": copy.deepcopy(positions),
            "frames": 104,
            "beat": "老单把手放到开关旁。",
            "visual": "Close on the older keeper. He rests a hand beside the switch, eyes on the technician.",
            "speech": {
                "mode": "native",
                "actor": "shan",
                "text": "再亮一次，他们就知道了。",
                "cue_in": 10,
                "cue_out": 95,
            },
        },
        {
            "id": "S04",
            "mode": "reference",
            "scene": "booth",
            "axis": "A",
            "positions": copy.deepcopy(positions),
            "size": "detail",
            "frames": 72,
            "trim": 6,
            "speed": 1.125,
            "beat": "两人同时推合开关。",
            "visual": "Two sleeves enter on opposite sides and slide the brass lever forward together. Track the lever, ending on a tiny lit dial.",
            "sound": "Contact click and electrical hum.",
            "speech": {"mode": "ambience"},
        },
        {
            "id": "S05",
            "mode": "continue",
            "from": "S04",
            "scene": "booth",
            "size": "detail",
            "frames": 82,
            "beat": "仪表指针稳定在绿色区域。",
            "visual": "Continue from the lit dial. The needle steadies in the green zone as the glass fills with warm light.",
            "sound": "A relay closes.",
            "speech": {"mode": "ambience"},
        },
        {
            "id": "S06",
            "mode": "reference",
            "scene": "port",
            "size": "wide",
            "frames": 110,
            "fade_out": 16,
            "beat": "远方闪了两次回灯。",
            "visual": "The island beacon and the ferry exchange two quick flashes across the open water. The horizon settles into silence.",
            "sound": "Gentle waves.",
            "speech": {
                "mode": "voiceover",
                "source": "system",
                "text": "海面上，传来了回答。",
                "cue_in": 6,
                "cue_out": 90,
            },
        },
    ]
    return {
        "id": "last_ferry",
        "title": "末班渡轮",
        "schema": SCHEMA,
        "language": "Chinese",
        "aspect": "landscape",
        "style": "Cinematic coastal dusk. Muted teal shadows, warm amber practical lights, light mist.",
        "concept": "海岛信号塔断电。新人与老守塔人合力点亮灯塔，回应夜班渡轮。",
        "assets": {
            "lin": {
                "kind": "actor",
                "name": "林",
                "description": "the young adult female technician in an amber raincoat",
                "design": "Casting portrait of an adult East Asian woman, short dark hair, translucent amber raincoat, neutral background.",
                "delivery": "softly but urgently",
            },
            "shan": {
                "kind": "actor",
                "name": "老单",
                "description": "the older male keeper with grey hair wearing a dark teal uniform",
                "design": "Older East Asian male lighthouse keeper with silver hair and a dark teal uniform, neutral background.",
                "delivery": "calmly in a gravelly low voice",
            },
            "port": {
                "kind": "location",
                "name": "夜港",
                "design": "Wide reference of an island beacon, harbour and small ferry at twilight.",
            },
            "booth": {
                "kind": "location",
                "name": "控制室",
                "design": "Weathered island lighthouse switchboard booth. Brass breaker at frame left, rain-streaked window right.",
            },
        },
        "chapters": [
            {"id": "C01", "title": "断电", "shots": shots[:3]},
            {"id": "C02", "title": "回灯", "shots": shots[3:]},
        ],
    }


def storyboard(film: Film):
    blocks = [
        f"# {film.data['title']}",
        "",
        film.data.get("concept", ""),
        "",
        f"{len(film.shots)} 镜 · {film.frames / FPS:.2f} s · {FPS} fps · {film.data['aspect']}",
        "",
        "## 人物和场景",
        "",
    ]
    for k, a in film.assets.items():
        blocks.append(f"- **{a['name']}** ({k}) {a.get('description', a.get('design', a['kind']))}")
    cursor = 0
    for ch in film.data["chapters"]:
        blocks.extend(
            [
                "",
                f"## {ch['title']} · {duration(ch['shots']) / FPS:.2f} s",
                "",
                "| 镜号 | 入点 | 时长 | 事件 | 景别 | 声音 |",
                "|---|---|---:|---|---|---|",
            ]
        )
        for shot in ch["shots"]:
            v = shot["speech"]
            cols = [
                shot["id"],
                frames_to_time(cursor),
                f"{shot['frames'] / FPS:.2f}s",
                shot["beat"],
                shot.get("size", "medium"),
                v.get("text", v["mode"]),
            ]
            blocks.append(
                "| " + " | ".join(c.replace("|", r"\|").replace("\n", " ") for c in cols) + " |"
            )
            cursor += shot["frames"] - shot.get("overlap", 0)
    blocks.append("")
    return "\n".join(blocks)


def create(root: Path, data):
    film = Film(data, root)
    require(not root.exists(), "EXISTS", "新工程需要一个尚不存在的文件夹")
    root.mkdir(parents=True)
    (root / "assets").mkdir()
    save(root / "film.json", data)
    put_text(root / "storyboard.md", storyboard(film))
    return film
