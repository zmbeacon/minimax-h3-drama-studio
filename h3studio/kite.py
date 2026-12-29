"""Build the five-shot 'After the Wind' project without a network connection."""

from __future__ import annotations

import os
import tempfile
from importlib import resources
from pathlib import Path

from .draft import create
from .film import Film
from .kite_art import draw_plane, plates
from .media import available_font, capabilities, ff
from .screenplay import import_script
from .util import require


def _mark(x, y, w, angle=0):
    return {"x": x, "y": y, "width": w, **({"angle": angle} if angle else {})}


def _plane(name, start, end=None, *, path=(), begin=0, end_at=0, **params):
    data = {"asset": name, "start": _mark(*start), **params}
    if end:
        data["end"] = _mark(*end)
    if path:
        data["path"] = [{"frame": frame, **_mark(*values)} for frame, *values in path]
    if begin:
        data["in"] = begin
    if end_at:
        data["out"] = end_at
    return data


def _scenes():
    # Coordinates are in fractions of picture dimensions. One clock keeps the lamps on the houses.
    first = [
        _plane("sky", (0.505, 0.502, 1.034), (0.491, 0.489, 1.088)),
        _plane("station", (0.513, 0.514, 1.066), (0.454, 0.471, 1.18)),
        _plane(
            "kite",
            (0.63, -0.12, 0.126, -13),
            (0.433, 0.414, 0.116, -17),
            path=[
                (28, 0.552, 0.192, 0.15, 7),
                (55, 0.496, 0.246, 0.151, -5),
                (90, 0.511, 0.298, 0.128, 4),
                (119, 0.437, 0.387, 0.119, -15),
            ],
        ),
        _plane("forest", (0.56, 0.5, 1.185), (0.411, 0.47, 1.32)),
        _plane(
            "title",
            (0.786, 0.131, 0.344),
            (0.786, 0.143, 0.344),
            begin=13,
            end_at=117,
            fade_in=21,
            fade_out=18,
        ),
    ]
    near = (0.314, 0.513, 0.45), (0.305, 0.511, 0.49)
    second = [
        _plane("sky", (0.513, 0.478, 1.22), (0.504, 0.478, 1.285)),
        _plane(
            "kite",
            (0.571, 0.405, 0.158, -9),
            (0.589, 0.422, 0.173, -10),
            path=[(44, 0.579, 0.41, 0.161, -5), (87, 0.574, 0.416, 0.166, -11)],
        ),
        _plane("window", (0.52, 0.478, 1.064), (0.506, 0.465, 1.122)),
        _plane("ahe", *near),
        _plane("blinkA", *near, clock="shot", begin=46, end_at=50),
        _plane("radio", (0.807, 0.88, 0.27), (0.835, 0.892, 0.31)),
    ]
    third = [
        _plane("sky", (0.415, 0.487, 1.29), (0.449, 0.492, 1.23)),
        _plane("kite", (0.298, 0.453, 0.12, -11), (0.322, 0.455, 0.115, -12)),
        _plane("window", (0.487, 0.478, 1.16), (0.52, 0.474, 1.094)),
        _plane("gulan", (0.655, 0.52, 0.542), (0.68, 0.525, 0.521)),
        _plane("radio", (0.235, 0.792, 0.412), (0.26, 0.795, 0.37)),
    ]
    hills = (0.512, 0.46, 1.104), (0.427, 0.515, 1.244)
    fourth = [
        _plane("sky", (0.31, 0.182, 1.744), (0.256, 0.173, 1.84)),
        _plane("valley", *hills),
        *[_plane("lamp" + str(i), *hills, begin=19 + i * 34, clock="shot", fade_in=8) for i in range(3)],
    ]
    desk = (0.497, 0.51, 1.056), (0.393, 0.536, 1.267)
    fifth = [
        _plane("journal", *desk),
        _plane("entry", *desk, clock="shot", begin=50, fade_in=39),
        _plane("kite", (0.19, 0.746, 0.204, 5), (0.028, 0.846, 0.268, 5)),
        _plane(
            "pencil",
            (0.699, 0.453, 0.171, -6),
            (0.842, 0.621, 0.194, 7),
            path=[
                (46, 0.642, 0.385, 0.165, -5),
                (69, 0.779, 0.39, 0.173, 1),
                (83, 0.695, 0.541, 0.184, 3),
                (116, 0.833, 0.617, 0.193, 6),
            ],
        ),
    ]
    return first, second, third, fourth, fifth


def _signals():
    # Non-musical sounds only: a wind bed, a paper rustle, a small metal strike and pencil friction.
    return {
        "air": (
            "room",
            "山风",
            "anoisesrc=color=pink:seed=195:r=48000:d=18:a=0.75,highpass=f=75,lowpass=f=820,tremolo=f=0.19:d=0.66",
        ),
        "flutter": (
            "effect",
            "纸面翻动",
            "anoisesrc=color=pink:seed=29:r=48000:d=1.6:a=0.56,highpass=f=450,lowpass=f=5800,tremolo=f=6.45:d=0.92,afade=t=in:d=0.15,afade=t=out:st=0.58:d=1.02",
        ),
        "tap": (
            "effect",
            "金属片轻响",
            "anoisesrc=color=white:seed=27:r=48000:d=0.91:a=0.64,bandpass=f=2754:width_type=h:width=31,volume=4,afade=t=in:d=0.006,afade=t=out:st=0.015:d=0.88:curve=exp",
        ),
        "pencilFX": (
            "effect",
            "铅笔在纸上划动",
            "anoisesrc=color=pink:seed=84:r=48000:d=1.9:a=0.72,highpass=f=2200,lowpass=f=4400,tremolo=f=4.32:d=1,tremolo=f=1.16:d=0.9,afade=t=in:d=0.18,afade=t=out:st=1.28:d=0.59",
        ),
    }


def example(resolution="720p"):
    script = (
        resources.files("h3studio").joinpath("resources", "kite.fountain").read_text(encoding="utf-8")
    )
    d = import_script(script)
    d.update(
        id="after_the_wind",
        resolution=resolution,
        style="Amber light, cobalt mountain folds, a cut-paper story at Weather Station 07.",
        concept=script,
        assets={},
    )
    labels = {
        "sky": "落日与山湖",
        "station": "七号站",
        "forest": "近景冷杉",
        "kite": "纸鸢",
        "ahe": "阿禾",
        "gulan": "顾岚",
        "title": "片名",
        "blinkA": "阿禾眨眼",
        "aheSoft": "阿禾轻声",
        "aheStrong": "阿禾重音",
        "gulanSoft": "顾岚轻声",
        "gulanStrong": "顾岚重音",
        "window": "气象站内窗",
        "radio": "收音机",
        "journal": "夜间记录簿",
        "entry": "手写记录",
        "valley": "山下三户",
        "pencil": "铅笔",
    }
    for name in plates():
        kind = (
            "actor"
            if name in ("ahe", "gulan")
            else "location"
            if name in ("sky", "station", "valley")
            else "prop"
        )
        label = labels[name] if name in labels else "信号灯 " + str(int(name[-1]) + 1)
        d["assets"][name] = {
            "name": label,
            "kind": kind,
            "file": f"assets/{name}.png",
            "rights": "Original H3 Studio geometry, generated locally from the MIT example.",
        }
    for name, (kind, label, _) in _signals().items():
        d["assets"][name] = {
            "name": label,
            "kind": kind,
            "file": f"assets/{name}.wav",
            "rights": "Procedural noise and filters, generated locally for the rehearsal.",
        }
    scenes = _scenes()
    shots = [shot for chapter in d["chapters"] for shot in chapter["shots"]]
    durations = [144, 132, 122, 139, 173]
    for i, (s, layers, frames) in enumerate(zip(shots, scenes, durations, strict=True)):
        for key in ("positions", "scene", "axis"):
            s.pop(key)
        s.update(mode="layers", frames=frames, layers=layers)
        if "text" in s["speech"]:
            s["speech"].update(mode="voiceover", source="system", cue_in={1: 21, 2: 15, 4: 17}[i])
            if i in (1, 2):
                s["speech"]["actor"] = "ahe" if i == 1 else "gulan"
                who = s["speech"]["actor"]
                s["response"] = {"follow": who, "soft": who + "Soft", "strong": who + "Strong"}
        else:
            s["speech"] = {"mode": "mute"}
    shots[0].update(transition="dissolve", overlap=12)
    shots[3].update(transition="dissolve", overlap=14)
    shots[-1].update(fade_out=23)
    d["translations"] = {
        "en": {
            "S0002": "No wind. Why do I still hear bells?",
            "S0003": "The valley is telling us they're safe.",
            "S0005": "That night, we added a line to the station log.",
        }
    }
    d["room"] = {"asset": "air", "gain_db": -3}
    d["effects"] = [
        {"asset": "flutter", "shot": "S0001", "at": 13, "gain_db": -7},
        {"asset": "flutter", "shot": "S0001", "at": 96, "gain_db": -9},
        {"asset": "tap", "shot": "S0001", "at": 111, "gain_db": -4},
        {"asset": "tap", "shot": "S0001", "at": 119, "gain_db": -11},
        {"asset": "tap", "shot": "S0002", "at": 7, "gain_db": -7},
        {"asset": "tap", "shot": "S0004", "at": 21, "gain_db": -5},
        {"asset": "tap", "shot": "S0004", "at": 55, "gain_db": -8},
        {"asset": "tap", "shot": "S0004", "at": 89, "gain_db": -9},
        {"asset": "pencilFX", "shot": "S0005", "at": 47, "gain_db": -4},
        {"asset": "flutter", "shot": "S0005", "at": 114, "gain_db": -14},
    ]
    return d


def create_kite(root: Path, progress=None, *, resolution="720p"):
    require(not root.exists(), "EXISTS", "新工程需要一个尚不存在的文件夹")
    jobs = plates()
    foley = _signals()
    caps = capabilities("kite")
    require(caps["ok"], "TOOL_MISSING", f"图层合成缺少 {caps['missing']}")
    font = available_font()
    total = len(jobs) + len(foley)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".kite-", dir=root.parent) as tmp:
        prepared = Path(tmp) / "film"
        f = create(prepared, example(resolution))
        for i, (name, (painter, size)) in enumerate(jobs.items(), 1):
            if progress:
                progress(i, total, f.assets[name]["name"])
            draw_plane(
                name,
                painter,
                size,
                prepared / f.assets[name]["file"],
                font,
                scale=2 if resolution == "1080p" else 1,
            )
        for i, (name, (_, label, chain)) in enumerate(foley.items(), len(jobs) + 1):
            if progress:
                progress(i, total, label)
            ff(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    chain,
                    "-ac",
                    "2",
                    "-ar",
                    "48000",
                    "-c:a",
                    "pcm_s16le",
                    prepared / f.assets[name]["file"],
                ]
            )
        f.inventory()
        require(not root.exists(), "EXISTS", "工程目录已存在")
        os.rename(prepared, root)
    return Film.load(root)
