"""Illustrated blocking for previsualization. Figural motion follows the authored marks.

Coordinates use a normalized stage, projected into the active aspect ratio. Figures are
assembled from their joints at each pose. No model, asset fetch or composited stills.
"""

from __future__ import annotations

import math
import random
import re

from . import FPS
from .captions import wrap_lines
from .util import fingerprint

FABRICS = ("D88B46", "397986", "B24B45", "748454", "8572A1", "CEAD71", "356997", "96745D", "AE6643")
COLOURS = (
    ("amber|ochre|yellow|橙|黄|赭", "EBA14A"),
    ("red|scarlet|crimson|红", "C95441"),
    ("indigo|navy|blue|蓝|靛", "39678B"),
    ("teal|青", "34837E"),
    ("green|绿", "6A8158"),
    ("white|白", "DDD6C8"),
    ("black|黑", "354052"),
)


def _description(a):
    return " ".join(a.get(k, "") for k in ("name", "description", "design")).lower()


def color(a, look):
    desc = look.lower() + " " + _description(a)
    hit = min(((m.start(), value) for p, value in COLOURS if (m := re.search(p, desc))), default=None)
    return hit[1] if hit else FABRICS[int(fingerprint(a["name"])[:4], 16) % len(FABRICS)]


def zone(name, index, total):
    x = name.casefold()
    left = bool(re.search(r"\bleft\b|左", x))
    right = bool(re.search(r"\bright\b|右", x))
    center = bool(re.search(r"cent(?:er|re)|middle|中", x))
    outer = bool(re.search(r"\bfar\b|outer|边|远", x))
    if left != right:
        side = 1 if right else -1
        return 0.5 + side * (0.115 if center else 0.335 if outer else 0.235)
    return 0.5 if center else (index + 1) / (total + 1)


def _object(a):
    desc = _description(a)
    if re.search(r"watch|clock|表|钟", desc):
        return "watch"
    if re.search(r"letter|ticket|envelope|信封|车票|票根", desc):
        return "letter"
    if re.search(r"lamp|light|灯", desc):
        return "lantern"
    return "object"


def clock_time(asset):
    token = re.search(r"(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)(?!\d)", _description(asset))
    return f"{int(token[1]):02}:{token[2]}" if token else None


def clock_hands(value):
    hour, minute = map(int, (value or "11:12").split(":"))
    return ((hour % 12 + minute / 60) * math.tau / 12, minute * math.tau / 60)


def stage_for(film, unit):
    s = film.node(unit)
    kind = s.get("kind", "shot")
    scene = film.assets[unit] if kind == "location" else film.assets.get(s.get("scene"), {})
    story = _description(scene) + " " + (s.get("visual", "") + " " + s.get("beat", "")).lower()
    if re.search(r"station|platform|railway|train|站台|月台|车站|列车", story):
        environment = "platform"
    elif re.search(r"ocean|pier|harbou?r|light[h ]?ouse|sea|shore|河|海|岸|码头", story):
        environment = "water"
    else:
        environment = "studio"
    cast = []
    positions = s.get("positions", {}) if kind == "shot" else {}
    if kind == "actor":
        positions = {unit: {"zone": "center", "facing": "right"}}

    def held(p):
        return [_object(film.assets[obj]) for obj in p.get("holding", [])]

    featured = []
    for i, k in enumerate(sorted(positions)):
        a = film.assets[k]
        start = positions[k]
        end = s.get("end", {}).get(k, start)
        desc = _description(a)
        cast.append(
            {
                "id": k,
                "name": a["name"],
                "color": color(a, start.get("look", "")),
                "cap": bool(re.search(r"uniform|cap\b|station agent|制服|站务|帽", desc)),
                "scarf": bool(re.search(r"scarf|围巾", desc)),
                "hair": "A9B7BB"
                if re.search(r"grey hair|gray hair|silver hair|银发|白发", desc)
                else "282A37",
                "x": zone(start["zone"], i, len(positions)),
                "to": zone(end["zone"], i, len(positions)),
                "dir": start["facing"],
                "end_dir": end["facing"],
                "held": held(start),
                "after": held(end),
            }
        )
        featured += held(start) + held(end)
    props = [_object(film.assets[k]) for k in s.get("props", [])]
    known = list(s.get("props", []))
    for poses in (positions, s.get("end", {})):
        for actor in sorted(poses):
            known.extend(poses[actor].get("holding", []))
    watch = next((film.assets[k] for k in known if _object(film.assets[k]) == "watch"), {})
    if kind == "prop":
        props = [_object(s)]
        watch = s
    voice = s.get("speech", {})
    return {
        "style": "blocking-v3",
        "kind": kind,
        "place": scene.get("name", ""),
        "wall_time": clock_time(scene),
        "watch_time": clock_time(watch),
        "set": environment,
        "set_seed": int(
            fingerprint([film.id, s.get("scene", unit if kind == "location" else environment)])[:8], 16
        ),
        "cast": cast,
        "hero": next(iter(props + featured), None),
        "speaker": voice.get("actor") if voice.get("mode") == "native" else None,
        "trim": s.get("trim", 0),
        "span": round(s.get("speed", 1) * s.get("frames", 1)),
    }


def blend(a, b, t):
    return "".join(
        f"{round(int(a[i : i + 2], 16) * (1 - t) + int(b[i : i + 2], 16) * t):02X}" for i in (0, 2, 4)
    )


def smooth(x):
    t = max(0, min(1, x))
    return t * t * (3 - 2 * t)


def _stripe(b, x1, y1, x2, y2, width, ink, **kw):
    dx, dy = x2 - x1, y2 - y1
    scale = width * 0.5 / max(math.hypot(dx, dy), 0.001)
    nx, ny = dy * scale, -dx * scale
    b.poly(ink, [x1 + nx, y1 + ny, x2 + nx, y2 + ny, x2 - nx, y2 - ny, x1 - nx, y1 - ny], **kw)


def _clock(b, x, y, r, *, time=0, detail=False, reading=None):
    for f, c in [
        (1.06, "1A2533"),
        (1.01, "BB8243"),
        (0.95, "FFDB8A"),
        (0.89, "554839"),
        (0.85, "F4E2BC"),
    ]:
        b.disk(c, x, y, r * f)
    for i in range(60 if detail else 12):
        a = i * math.tau / (60 if detail else 12)
        u, v = math.sin(a), -math.cos(a)
        major = i % 5 == 0 or not detail
        t = 0.64 if major else 0.75
        _stripe(
            b,
            x + r * u * t,
            y + r * v * t,
            x + r * u * 0.82,
            y + r * v * 0.82,
            max(1, r * (0.035 if major else 0.012)),
            "4A4640",
        )
    hour, minute = clock_hands(reading)
    for ang, length, w, col in (
        (hour, 0.47, 0.065, "242D3A"),
        (minute, 0.7, 0.038, "242D3A"),
        (time, 0.68, 0.022, "C45D38"),
    ):
        _stripe(
            b, x, y, x + math.sin(ang) * r * length, y - math.cos(ang) * r * length, max(1, r * w), col
        )
    b.disk("302D35", x, y, max(2, r * 0.07))


def _prop(b, kind, x, y, r, t=0, detail=False, reading=None):
    if kind == "watch":
        b.disk("C89550", x, y - 1.2 * r, 0.23 * r)
        b.disk("344452", x, y - 1.2 * r, 0.145 * r)
        b.rect("DBA85B", x - 0.13 * r, y - 1.17 * r, 0.26 * r, 0.24 * r)
        if r >= 26:
            _clock(b, x, y, r, time=t * math.pi * 2, detail=detail, reading=reading)
        else:
            b.disk("B9753C", x, y, r)
            b.disk("FFDC91", x, y, r * 0.83)
            for length, ang in zip((0.45, 0.68), clock_hands(reading), strict=True):
                _stripe(
                    b, x, y, x + math.sin(ang) * r * length, y - math.cos(ang) * r * length, 2, "29373B"
                )
    elif kind == "letter":
        b.rect("B5744F", x - r * 1.45, y - r * 0.8, r * 2.9, r * 1.6)
        b.rect("FDEBC9", x - r * 1.4, y - r * 0.82, r * 2.8, r * 1.48)
        b.poly("E1C091", [x - r * 1.4, y - r * 0.82, x, y + r * 0.25, x + r * 1.4, y - r * 0.82])
        b.disk("B74A33", x, y + r * 0.15, max(3, 0.18 * r))
    elif kind == "lantern":
        b.disk("FFBA4C", x, y, r * 2, opacity=0.22)
        b.rect("FFC85F", x - 0.74 * r, y - r, 1.48 * r, 2 * r)
        b.rect("39414C", x - 0.9 * r, y - r, 0.9 * 2 * r, 0.27 * r)
        b.rect("4A4145", x - 0.9 * r, y + 0.8 * r, 0.9 * 2 * r, 0.25 * r)
        b.disk("FFF1CE", x, y, 0.4 * r)
    else:
        b.rect("B66F41", x - r, y - r, 2 * r, 2 * r)
        b.rect("FDCB77", x - r, y - r, 2 * r, 0.3 * r)
        b.rect("EEE2B7", x - r * 0.15, y - r, 0.3 * r, 2 * r)


def _background(b, stage, top, floor, duration, *, macro=False):
    rng = random.Random(stage["set_seed"])
    w, h = b.w, b.h
    platform = stage["set"] == "platform"
    water = stage["set"] == "water"
    horizon = round(top + (floor - top) * 0.53)
    # Gradient, low sun, two ridges, skyline and last windows to catch the light.
    for i in range(48):
        t = i / 47
        hue = blend("386083", "F4B17A", t) if platform else blend("275066", "E7AE80", t)
        b.rect(hue, 0, top + i * (horizon - top + 10) / 48, w, (horizon - top + 10) / 48 + 2)
    x0, y0 = 0.76 * w, horizon - 0.17 * (floor - top)
    r = min(64, 0.115 * (floor - top))
    b.disk("FFBD80", x0, y0, r * 1.5, opacity=0.17)
    b.disk("FFDD9E", x0, y0, r)
    for _ in range(13):
        b.rect(
            "FFC894",
            rng.randrange(w),
            rng.uniform(top + 40, horizon - 20),
            rng.randint(24, 94),
            2,
            move=(-33, 0),
            period=duration,
            opacity=0.48,
        )
    for n, c in enumerate(("8A7371", "565463")):
        for i in range(-1, 11):
            x = i * w / 10
            y = horizon - rng.uniform(0.06, 0.19) * (floor - top) / (1 + n * 0.4)
            b.poly(c, [x - w * 0.18, horizon + 12, x, y, x + w * 0.18, horizon + 12])
    for i in range(19):
        x = i * w / 18
        y = horizon - rng.randint(12, 48)
        b.rect("434B5D", x, y, w / 17, horizon - y + 8)
        for j in range(1, 4):
            if rng.random() < 0.45:
                b.rect("FFCA83", x + 6 * j, y + 5, 3, 4)
    b.rect("253744", 0, horizon, w, h - horizon)
    if water:
        b.rect("416578", 0, horizon, w, floor - horizon)
        for _ in range(55):
            x = rng.uniform(-50, w)
            y = rng.uniform(horizon, floor - 5)
            b.rect(
                "F8B170" if abs(x - x0) < 0.15 * w else "89A9AB",
                x,
                y,
                rng.randint(5, 83),
                rng.randint(1, 3),
                move=(rng.randint(-48, 34), 0),
                period=duration,
                opacity=0.64,
            )
    if platform:
        # A single train passes behind the canopy supports in real time.
        base = floor - (floor - top) * 0.085
        height = (floor - horizon) * 0.85
        travel = int(w * 0.48)
        parked = bool(stage["cast"]) or macro
        tag = {"move": (0 if parked else -travel, 0), "period": max(1, round(duration * 0.83))}
        pitch = round(height * 3.6)
        for j in range(-1, math.ceil(w * 1.5 / pitch) + 1):
            x = j * pitch - (travel if parked else 0)
            y = base - height
            b.rect("A89C89", x, y, pitch - 4, height, **tag)
            b.rect("E1C9A6", x, y + 5, pitch - 4, height * 0.7, **tag)
            b.rect("B84F39", x, y + height * 0.63, pitch - 4, height * 0.082, **tag)
            b.rect("484B59", x, y + height * 0.86, pitch - 4, height * 0.14, **tag)
            for k in range(7):
                x1 = x + height * (0.11 + 0.48 * k)
                b.rect("324A57", x1, y + height * 0.16, height * 0.40, height * 0.365, **tag)
                b.rect("617A7F", x1 + 3, y + height * 0.17, height * 0.35, height * 0.07, **tag)
                b.rect("E4AA73", x1 + 3, y + height * 0.44, height * 0.35, height * 0.068, **tag)
            b.rect("344751", x + height * 3.03, y + height * 0.08, height * 0.46, height * 0.78, **tag)
            b.rect("587078", x + height * 3.07, y + height * 0.11, height * 0.36, height * 0.32, **tag)
            b.rect("29343E", x + height * 3.24, y + height * 0.08, 3, height * 0.75, **tag)
        b.rect("162B36", 0, base, w, 18)
    if not water:
        # Uprights, angled trusses and lamps.
        col = "1C3341"
        for fx in (0.044, 0.5, 0.956):
            x = round(fx * w)
            b.rect(col, x - 11, top, 22, floor - top + 10)
            b.rect("405866", x - 10, top, 4, floor - top + 10)
            b.rect("172B38", x - 20, floor - 41, 40, 63)
            if platform:
                for s in (-1, 1):
                    _stripe(b, x, top + 115, x + 125 * s, top, 13, col)
        b.rect("112939", 0, top, w, 15)
        b.rect("AB835B", 0, top + 15, w, 3)
        for x in (0.22 * w, 0.78 * w):
            b.rect("243443", x - 33, top + 18, 66, 8)
            b.rect("FFDD96", x - 27, top + 26, 54, 5)
            b.poly(
                "FFCF80",
                [x - 27, top + 31, x + 27, top + 31, x + 105, horizon, x - 105, horizon],
                opacity=0.075,
            )
        if platform and not macro:
            _clock(
                b,
                w / 2,
                top + (horizon - top) * 0.47,
                min(0.205 * (horizon - top), 58),
                time=0.34,
                reading=stage["wall_time"],
            )
        elif not platform:
            b.rect("173143", 0, horizon + 21, w, 12)
            for j in range(13):
                b.rect("203748", j * w / 12, horizon + 33, 7, floor - horizon)
    b.rect("223945", 0, floor, w, h - floor)
    b.rect("D79657", 0, floor, w, 3)
    if platform:
        b.rect("BD884D", 0, floor + 4, w, 7)
        for j in range(62):
            b.rect("E4A956", j * w / 60, floor + 15, w / 90, 4)
    for j in range(-12, 13):
        _stripe(b, w * 0.5 + j * w * 0.1, floor + 20, w * 0.5 + j * w * 0.23, h, 2, "39505B")
    for j in range(1, 6):
        b.rect("182F3C", 0, floor + 9 * j * j + 18, w, 2)


def _ellipse(b, c, x, y, w, h, alpha=1):
    b.poly(
        c,
        [
            v
            for i in range(24)
            for v in (x + w * math.cos(i * math.tau / 24), y + h * math.sin(i * math.tau / 24))
        ],
        opacity=alpha,
    )


def _limb(b, p, q, a, z, c):
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = max(math.hypot(dx, dy), 0.01)
    nx, ny = dy / length * 0.5, -dx / length * 0.5
    b.poly(
        c,
        [
            p[0] - nx * a,
            p[1] - ny * a,
            p[0] + nx * a,
            p[1] + ny * a,
            q[0] + nx * z,
            q[1] + ny * z,
            q[0] - nx * z,
            q[1] - ny * z,
        ],
    )


def _joint(start, end, length, side):
    dx, dy = end[0] - start[0], end[1] - start[1]
    d = max(math.hypot(dx, dy), 0.001)
    offset = math.sqrt(max(0, length**2 - (d * 0.5) ** 2))
    return (
        (start[0] + end[0]) * 0.5 + side * dy / d * offset,
        (start[1] + end[1]) * 0.5 - side * dx / d * offset,
    )


def _foot(x0, x1, time, scale, leg):
    # One supporting foot stays planted while its partner passes through a swing phase.
    if abs(x1 - x0) < scale * 0.05:
        return x0 + (leg - 0.5) * 0.132 * scale, 0
    steps = max(2, math.ceil(abs(x1 - x0) / (0.255 * scale)))
    t = min(time * steps, steps - 1e-8)
    k = math.floor(t)
    p = t - k
    mid = k / steps
    if leg == k % 2:
        lo, hi = max(0, k - 1) / steps, min(steps, k + 1) / steps
        mid = lo + (hi - lo) * smooth(p)
        lift = math.sin(math.pi * p) * 0.067
    else:
        lift = 0
    return x0 + (x1 - x0) * mid + (leg - 0.5) * 0.085 * scale, lift * scale


def _actor(b, a, foot_y, h, t, focus, exchange, reading):
    w = b.w
    x0, x1 = round(w * a["x"]), round(w * a["to"])
    walk = smooth((t - 0.08) / 0.76)
    x = x0 + (x1 - x0) * walk
    facing = a["dir"] if t < 0.57 else a["end_dir"]
    direction = -1 if facing == "left" or facing in ("neutral", "away") and x > w / 2 else 1
    hue = a["color"]
    shadow = blend(hue, "0D2538", 0.46)
    light = blend(hue, "FFEDD0", 0.27)
    skin = "E9AC80"
    hair = a["hair"]
    steps = max(2, math.ceil(abs(x1 - x0) / (0.255 * h)))
    phase = walk * math.pi * steps
    moving = abs(x1 - x0) > h * 0.05
    swing = math.sin(phase) if moving else 0
    bob = abs(swing) * 0.013 + math.sin(t * math.tau) * 0.004
    floor = foot_y + bob * h

    def xy(u, v):
        return x + direction * u * h, floor - v * h

    def poly(c, *points):
        b.poly(c, [value for pt in points for value in xy(*pt)])

    _ellipse(b, "0B2333", x, foot_y + 0.006 * h, h * 0.19, h * 0.026, 0.72)
    for leg in (0, 1):
        foot_x, lift = _foot(x0, x1, walk, h, leg)
        ankle = (foot_x, foot_y - lift - 0.049 * h)
        hip = xy((leg - 0.5) * 0.074, 0.49)
        knee = _joint(hip, ankle, h * 0.229, direction)
        c = "152836" if leg == 0 else "243849"
        _limb(b, hip, knee, h * 0.104, h * 0.079, c)
        b.disk(c, *knee, h * 0.0395)
        _limb(b, knee, ankle, h * 0.079, h * 0.058, c)
        b.poly(
            "111D2C",
            [
                foot_x - direction * 0.036 * h,
                ankle[1] - 0.008 * h,
                foot_x + direction * 0.03 * h,
                ankle[1] - 0.008 * h,
                foot_x + direction * 0.085 * h,
                ankle[1] + 0.027 * h,
                foot_x + direction * 0.084 * h,
                ankle[1] + 0.049 * h,
                foot_x - direction * 0.034 * h,
                ankle[1] + 0.049 * h,
            ],
        )
        _stripe(
            b,
            foot_x - direction * 0.035 * h,
            ankle[1] + 0.042 * h,
            foot_x + direction * 0.086 * h,
            ankle[1] + 0.042 * h,
            h * 0.009,
            "93765B",
        )
    # Far sleeve, collar, fitted jacket and identity accents.
    _limb(b, xy(0.042, 0.744), xy(0.092 - swing * 0.07, 0.47), h * 0.086, h * 0.054, shadow)
    poly("AF7256", (-0.037, 0.886), (0.028, 0.874), (0.035, 0.787), (-0.043, 0.779))
    poly(
        hue,
        (-0.115, 0.73),
        (-0.07, 0.79),
        (-0.035, 0.807),
        (0.02, 0.786),
        (0.063, 0.79),
        (0.105, 0.72),
        (0.087, 0.596),
        (0.116, 0.431),
        (-0.119, 0.439),
    )
    poly(shadow, (-0.115, 0.73), (-0.067, 0.773), (-0.05, 0.57), (-0.02, 0.435), (-0.119, 0.439))
    poly("EED6AA", (-0.042, 0.80), (0.032, 0.787), (0.073, 0.769), (0.049, 0.674))
    poly(light, (-0.067, 0.807), (-0.033, 0.81), (0.034, 0.704), (-0.048, 0.746))
    _stripe(b, *xy(0.047, 0.674), *xy(0.066, 0.44), max(1, 0.007 * h), shadow)
    if a["cap"]:
        poly("FFCA70", (0.026, 0.659), (0.086, 0.665), (0.086, 0.643), (0.027, 0.64))
        poly("132B42", (0.015, 0.786), (0.045, 0.783), (0.05, 0.707), (0.035, 0.682), (0.02, 0.71))
    if a["scarf"]:
        poly("A34236", (-0.066, 0.816), (0.052, 0.816), (0.086, 0.774), (-0.05, 0.77))
        poly("DB6842", (0.041, 0.79), (0.083, 0.782), (0.10, 0.616), (0.056, 0.626))
    # Adult profile. The face turns with the stage direction, never with the camera label.
    poly(
        skin,
        (-0.068, 0.939),
        (-0.033, 0.974),
        (0.036, 0.96),
        (0.064, 0.927),
        (0.061, 0.902),
        (0.082, 0.88),
        (0.061, 0.877),
        (0.047, 0.833),
        (-0.008, 0.838),
        (-0.059, 0.88),
    )
    if facing == "away":
        poly(hair, (-0.067, 0.952), (0.035, 0.958), (0.067, 0.90), (0.04, 0.834), (-0.054, 0.839))
    else:
        poly(
            hair,
            (-0.091, 0.891),
            (-0.088, 0.958),
            (-0.037, 0.99),
            (0.034, 0.981),
            (0.073, 0.947),
            (0.04, 0.927),
            (-0.014, 0.938),
            (-0.033, 0.899),
            (-0.031, 0.854),
            (-0.074, 0.854),
        )
        b.disk("C98765", *xy(-0.032, 0.883), 0.016 * h)
        _stripe(b, *xy(0.025, 0.912), *xy(0.052, 0.910), max(2, 0.006 * h), "48312C")
        if not 0.69 < t < 0.73:
            b.disk("1C2632", *xy(0.043, 0.897), 0.007 * h)
        _stripe(
            b,
            *xy(0.032, 0.855),
            *xy(0.054, 0.861 if focus and math.sin(t * 36) > 0 else 0.855),
            max(1.5, 0.006 * h),
            "834533",
        )
    if a["cap"]:
        poly(
            "182C42",
            (-0.098, 0.924),
            (-0.103, 0.978),
            (-0.049, 1.003),
            (0.06, 0.99),
            (0.077, 0.945),
            (0.128, 0.934),
            (0.072, 0.921),
        )
        _stripe(b, *xy(-0.086, 0.94), *xy(0.07, 0.947), h * 0.009, "EAC584")
        b.disk("FFD375", *xy(0.015, 0.964), 0.012 * h)
    if focus:
        _stripe(b, *xy(-0.112, 0.732), *xy(-0.073, 0.787), max(2, h * 0.01), "FFD386")
    # The two reach curves meet at the same point, then the receiver retracts the prop.
    held = a["held"] if t < 0.52 else a["after"]
    stretch = smooth((t - 0.18) / 0.26) * (1 - smooth((t - 0.61) / 0.25))
    sign = direction
    if exchange is not None:
        dx = (exchange - x) * sign / h
        hand = xy(0.135 + (max(0.1, min(0.39, dx)) - 0.135) * stretch, 0.57 + 0.092 * stretch)
    elif held:
        hand = xy(0.174, 0.609 + 0.02 * math.sin(t * math.pi))
    elif focus:
        hand = xy(0.118 + 0.09 * stretch, 0.51 + stretch * 0.13)
    else:
        hand = xy(-0.04 + 0.128 * swing, 0.433 + 0.042 * abs(swing))
    shoulder = xy(-0.068, 0.726)
    elbow = _joint(shoulder, hand, h * 0.184, -sign)
    _limb(b, shoulder, elbow, h * 0.086, h * 0.065, shadow)
    b.disk(shadow, *shoulder, h * 0.043)
    b.disk(hue, *elbow, h * 0.033)
    _limb(b, elbow, hand, h * 0.066, h * 0.046, hue)
    _limb(
        b, elbow, ((elbow[0] + hand[0]) * 0.5, (elbow[1] + hand[1]) * 0.5), h * 0.066, h * 0.055, light
    )
    b.disk(skin, *hand, h * 0.026)
    if held:
        _prop(b, held[0], hand[0], hand[1] + h * 0.035, h * 0.048, t / 12, reading=reading)


def _description_bar(b, spec, top):
    w = b.w
    if top < 130:
        return
    b.rect("0F2932", 0, 77, w, top - 76)
    stage = spec["stage"]
    wide = w >= 1100
    x = 205 if wide else 40
    limit = int((w - x - 34) / (16 if wide else 17))
    text = spec.get("slate", "")
    lines = wrap_lines(text, limit)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = lines[1][:-1] + "…"
    heading = (stage["place"] or "PREVIS") + "    /    " + spec["framing"].upper()
    if wide:
        b.label(heading[:20], 30, (top + 78) // 2, 21, "EEC184", True, 4)
    else:
        b.label(heading[:28], x, 105, 21, "EEC184", True, 4)
    base = 78 if wide else 129
    for i, line in enumerate(lines):
        y = (base + top) / 2 + (i - (len(lines) - 1) * 0.5) * (33 if wide else 40)
        b.label(line, x, int(y), 28 if wide else 33, "FFF5DE", True, 4)


def draw_stage(b, spec, rng):
    w, h = b.w, b.h
    stage = spec["stage"]
    cast = stage["cast"]
    seconds = spec.get("length", 1) / FPS
    top = 162 if w > 1100 else 226
    floor = round(h * 0.72)
    feet = round(h * 0.784)
    span = feet - top
    macro = (spec.get("framing") == "detail" or stage["kind"] == "prop") and stage["hero"]
    _background(b, stage, top, floor, round(seconds * 1000), macro=macro)
    animated = any(a["x"] != a["to"] or a["held"] != a["after"] for a in cast)
    n = 1 if spec["type"] == "image" else min(96, max(1, math.ceil(seconds * (12 if animated else 5))))
    if macro:
        b.rect("142B38", 0, top, w, feet - top + 64, opacity=0.63)
        r = min(w * 0.24, span * 0.35)
        for i in range(n):
            with b.interval(seconds * i / n, seconds * (i + 1) / n):
                _prop(
                    b,
                    stage["hero"],
                    w / 2,
                    top + 0.535 * span,
                    r,
                    math.floor(seconds * (i + 0.5) / n) / 60,
                    True,
                    reading=stage["watch_time"],
                )
        if stage["hero"] == "watch" and stage["wall_time"] and stage["watch_time"]:
            compare = f"站钟  {stage['wall_time']}      /      怀表  {stage['watch_time']}"
            b.label(compare, w // 2, int(top + span * 0.975), 28, "FFDC9C", True, 5)
    elif cast:
        mult = {"close": 1.24, "medium": 0.94, "detail": 1.18}.get(spec.get("framing"), 0.655)
        height = min(span * mult, w / max(1, len(cast)) * 2.08)
        feet = max(feet, top + height + 16)
        changers = [a for a in cast if a["held"] != a["after"]]
        for i in range(n):
            t = max(0, min(1, ((i + 0.5) / n * seconds * FPS - stage["trim"]) / max(1, stage["span"])))
            if n == 1:
                t = 0.32
            with b.interval(seconds * i / n, seconds * (i + 1) / n):
                for a in cast:
                    mid = (
                        w * sum(k["x"] for k in changers) / 2
                        if len(changers) == 2 and a in changers
                        else None
                    )
                    _actor(b, a, feet, height, t, stage["speaker"] == a["id"], mid, stage["watch_time"])
        line = "     /     ".join(
            ("● " if a["id"] == stage["speaker"] else "") + a["name"]
            for a in sorted(cast, key=lambda item: item["x"])
        )
        b.label(line[:32], w - 32, h - 92, 22, "FFDBA0", True, 6)
    if not cast and not macro and stage["kind"] == "shot" and not stage["place"]:
        # Generic set for unblocked ideas. The beat remains legible without invented cast.
        y = round(h * 0.565)
        b.rect("0C2531", w * 0.13, y - 26, w * 0.74, 53, opacity=0.83)
        b.label(
            "S T O R Y B O A R D     /     " + spec["framing"].upper(), w // 2, y, 22, "FFE3AE", True, 5
        )
    _description_bar(b, spec, top)
