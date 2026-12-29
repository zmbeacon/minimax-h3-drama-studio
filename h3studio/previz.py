"""Offline proxy renderer. These moving diagrams never call a generative model.

FFmpeg draws vector layers at frame time. A built-in calibration film exercises all six
cuts. Other scripts receive labelled blocking boards. No network, weight files or GPU.
"""

from __future__ import annotations

import math
import random
import tempfile
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from . import FPS
from .media import AAC, ENCODE, PROXY_TAG, available_font, ff
from .util import put_text

SIZES = {"landscape": (640, 360), "square": (480, 480), "portrait": (360, 640)}


def ass_color(h):
    return "&H" + h[4:] + h[2:4] + h[:2] + "&"


def escape(s):
    return s.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", " ")


class Board:
    def __init__(self, width, height, font):
        self.w = width
        self.h = height
        self.font = font
        self.events = []
        self.window = "0:00:00.00,0:03:00.00"
        self.header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Board,{font},28,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    @contextmanager
    def interval(self, a, b):
        def stamp(t):
            cs = round(t * 100)
            return f"{cs // 360000}:{(cs // 6000) % 60:02}:{(cs // 100) % 60:02}.{cs % 100:02}"

        prior = self.window
        self.window = stamp(a) + "," + stamp(b)
        try:
            yield
        finally:
            self.window = prior

    def event(self, tags, content, layer=0):
        self.events.append(
            f"Dialogue: {layer},{self.window},Board,,0,0,0,,{{\\bord0\\shad0{tags}}}{content}"
        )

    def draw(self, color, path, move=(0, 0), period=5000, opacity=1, extra=""):
        # libass uses the top left bounding corner as the alignment point for drawings.
        tags = f"\\move(0,0,{move[0]},{move[1]},0,{period})\\1c{ass_color(color)}\\alpha&H{round(255 * (1 - opacity)):02X}&"
        self.event(tags + extra + "\\p1", path)

    def poly(self, color, coords, **kw):
        points = list(zip(coords[::2], coords[1::2], strict=True))
        self.draw(
            color,
            f"m {int(points[0][0])} {int(points[0][1])} l "
            + " ".join(f"{int(x)} {int(y)}" for x, y in points[1:]),
            **kw,
        )

    def rect(self, color, x, y, w, h, **kw):
        self.poly(color, [x, y, x + w, y, x + w, y + h, x, y + h], **kw)

    def disk(self, color, x, y, r, **kw):
        self.poly(
            color,
            [
                int(z)
                for i in range(40)
                for z in (x + r * math.cos(i * math.pi / 20), y + r * math.sin(i * math.pi / 20))
            ],
            **kw,
        )

    def label(self, s, x, y, sz=30, color="F5EFD9", bold=False, align=7, extra=""):
        self.event(
            f"\\an{align}\\pos({x},{y})\\fs{sz}\\b{int(bold)}\\1c{ass_color(color)}" + extra,
            escape(s),
            3,
        )

    def text(self):
        return self.header + "\n".join(self.events) + "\n"


def harbour(b, rng, final):
    b.rect("314B62", 0, 0, 1280, 720)
    for i in range(26):
        t = i / 25
        c = f"{int(38 + 112 * t):02X}{int(64 + 90 * t):02X}{int(86 + 51 * t):02X}"
        b.rect(c, 0, 115 + i * 12, 1280, 14)
    b.disk("FBCC88", 403, 264, 61)
    for x, y, w in [(90, 226, 172), (333, 249, 168), (351, 271, 215), (259, 316, 186), (858, 310, 198)]:
        b.rect("AEC8BE", x, y, w, 4, move=(56, 0), opacity=0.5)
    b.poly(
        "476575",
        [
            -30,
            422,
            48,
            363,
            117,
            385,
            217,
            355,
            346,
            389,
            456,
            375,
            633,
            406,
            748,
            383,
            858,
            422,
            1280,
            421,
            1280,
            517,
            -30,
            510,
        ],
        move=(-13, 0),
    )
    b.rect("1C4254", 0, 418, 1280, 303)
    for _ in range(58):
        b.rect(
            rng.choice(["79A9A7", "F9C88C", "4B7D87"]),
            rng.randrange(-90, 1200),
            rng.randrange(420, 655),
            rng.randrange(12, 126),
            rng.randrange(2, 6),
            opacity=0.42,
            move=(rng.randrange(40, 100), 0),
        )
    # Light station and basalt island
    b.poly(
        "122C39", [691, 455, 794, 404, 944, 381, 1043, 411, 1123, 397, 1281, 446, 1281, 480, 741, 477]
    )
    b.poly("E5D5AA", [879, 403, 903, 238, 953, 238, 974, 404])
    b.poly("A43F32", [894, 295, 960, 295, 964, 329, 889, 329])
    b.poly("253D49", [935, 399, 937, 236, 953, 236, 974, 404], opacity=0.44)
    b.rect("132F3B", 891, 218, 73, 30)
    b.rect("223646", 903, 183, 50, 38)
    b.poly("17313E", [890, 185, 928, 157, 966, 185])
    b.rect("223646", 926, 133, 4, 31)
    b.rect("142937", 916, 350, 16, 22)
    b.rect("142937", 916, 268, 16, 16)
    b.rect("112C37", 979, 347, 93, 66)
    b.poly("A24332", [961, 354, 991, 319, 1068, 321, 1083, 354])
    b.rect("FDBF63", 992, 366, 22, 22)
    if final:
        light = r"\alpha&HFF&\t(400,600,\alpha&H00&)\t(1350,1560,\alpha&HFF&)\t(1850,2000,\alpha&H00&)"
        beam = r"\alpha&HFF&\t(400,600,\alpha&HB0&)\t(1350,1560,\alpha&HFF&)\t(1850,2000,\alpha&HB0&)"
    else:
        light = r"\t(1150,1500,\alpha&HFF&)"
        beam = r"\alpha&HC0&\t(1150,1500,\alpha&HFF&)"
    b.poly("FFD48A", [930, 192, 930, 213, 0, 398, 0, 183], extra=beam)
    b.rect("FFE9A1", 910, 188, 36, 28, extra=light)
    drift = (140 if not final else 62, 0)
    x = 165 if not final else 514
    for c, x1, y, w, h in [
        ("A7462D", 60, 412, 23, 58),
        ("132A39", 90, 406, 4, 45),
        ("EEDABA", 24, 449, 133, 34),
        ("243F49", 39, 457, 112, 13),
        ("172E38", 0, 484, 184, 9),
    ]:
        b.rect(c, x + x1, y, w, h, move=drift)
    for i in range(5):
        b.rect("F1C174", x + 46 + i * 22, 459, 11, 9, move=drift, extra=light if final else "")
    b.poly("122935", [x - 9, 480, x + 202, 480, x + 169, 519, x + 15, 519], move=drift)
    b.poly("EFF6E0", [x - 124, 529, x + 37, 516, x + 100, 518, x + 44, 525], move=drift, opacity=0.8)
    b.poly("0A1F2A", [-5, 603, 68, 568, 151, 611, 316, 603, 457, 723, -5, 723], move=(-74, 0))


def booth(b, reverse):
    b.rect("203942", 0, 0, 1280, 720)
    b.rect("50818B", 296, 116, 650, 363)
    b.disk("F0AE58", 628, 262, 42)
    b.poly("2A505D", [295, 398, 409, 321, 590, 391, 716, 354, 819, 379, 946, 334, 946, 480, 295, 480])
    for i in range(24):
        x = 328 + i * 24
        y = 130 + (i * 101) % 210
        b.poly("BBDEDE", [x, y, x + 3, y, x - 16, y + 77, x - 19, y + 77], opacity=0.45, move=(-12, 48))
    for x in [272, 487, 711, 931]:
        b.rect("0F2432", x, 79, 28, 413)
    b.rect("0F2432", 275, 446, 690, 39)
    b.rect("14262D", 1076, 151, 14, 356)
    for x in [133, 1097]:
        b.rect("D79748", x, 124, 103, 17)
    b.poly("142129", [0, 560, 680, 478, 1280, 519, 1280, 720, 0, 720])
    # Stylised silhouettes with independent blocking and reaction
    for a in (0, 1):
        x = 328 if a == 0 else 890
        d = 1 if a == 0 else -1
        change = (d * (29 if a == int(reverse) else 4), 7)
        skin = "EFAD73" if a == 0 else "C18664"
        coat = "DEA244" if not a else "28505A"
        hair = "141F2B" if not a else "97A4A1"
        b.poly(
            coat,
            [x - 142, 660, x - 125, 446, x - 53, 389, x + 41, 386, x + 127, 452, x + 174, 665],
            move=change,
        )
        b.poly(
            "132D36",
            [x - 145 * d, 660, x - 115 * d, 439, x - 48 * d, 408, x + 29 * d, 665],
            opacity=0.5,
            move=change,
        )
        b.rect(skin, x - 32, 339, 64, 80, move=change)
        b.poly(
            skin,
            [
                x - 82 * d,
                252,
                x + 39 * d,
                218,
                x + 66 * d,
                292,
                x + 82 * d,
                321,
                x + 63 * d,
                324,
                x + 55 * d,
                367,
                x + 24 * d,
                394,
                x - 48 * d,
                367,
            ],
            move=change,
        )
        b.poly(
            hair,
            [
                x - 85 * d,
                361,
                x - 106 * d,
                257,
                x - 48 * d,
                197,
                x + 34 * d,
                200,
                x + 80 * d,
                239,
                x + 88 * d,
                266,
                x + 13 * d,
                250,
                x - 12 * d,
                302,
                x - 38 * d,
                302,
                x - 44 * d,
                366,
            ],
            move=change,
        )
        b.rect("122333", x + 44 * d - 7, 295, 14, 6, move=change)
        b.poly("F3DDB4", [x - 55, 401, x, 416, x + 60, 396, x + 11, 470], move=change)
        if a == int(reverse):
            b.rect("FFC562", x - 141, 164, 35, 5)
            b.rect("FFC562", x - 141, 164, 5, 35)
    b.poly("152B35", [464, 622, 500, 492, 704, 492, 764, 622])
    for i in range(5):
        b.disk("E6AF54", 552 + i * 30, 522, 6)


def dial(b, on):
    b.rect("203E46", 0, 0, 1280, 720)
    for r, col in ((294, "102830"), (264, "B7844E"), (253, "0E222B"), (224, "F0DEB6")):
        b.disk(col, 640, 387, r)
    for i in range(31):
        a = math.radians(-200 + i * 7)
        x, y = math.cos(a), math.sin(a)
        d = 176 if i % 5 == 0 else 192
        b.poly(
            "247E65" if i > 20 else "303D39",
            [
                642 + 211 * x,
                387 + 211 * y,
                637 + 211 * x,
                386 + 211 * y,
                636 + d * x,
                387 + d * y,
                641 + d * x,
                387 + d * y,
            ],
        )
    b.label("V  /  24", 640, 499, 27, "24383E", True, 5)
    rot = (
        r"\org(640,387)\frz-107\t(0,1100,\frz-121)"
        if on
        else r"\org(640,387)\frz22\t(350,2900,\frz-107)"
    )
    b.poly("B0402C", [442, 351, 646, 374, 646, 399], extra=rot)
    b.disk("212D34", 640, 387, 25)
    b.disk("A66F34", 640, 387, 9)
    for x in [206, 1073]:
        b.disk("0B1C22", x, 348, 66)
        b.disk("BE8342", x, 348, 51)
        b.disk("FFD077", x, 348, 46, extra="" if on else r"\alpha&HFF&\t(1900,2500,\alpha&H00&)")


def lines(text, limit, maximum=3):
    result = []
    current = ""
    used = 0
    for char in " ".join(text.split()):
        n = 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        if used + n > limit:
            result.append(current)
            if len(result) == maximum:
                result[-1] = result[-1][:-1] + "…"
                return result
            used = 0
            current = ""
        used += n
        current += char
    return [*result, current]


def render_proxy(job, path: Path, film_id, *, tiny=False):
    spec = job["camera"]
    key = job["unit"]
    still = spec["type"] == "image"
    width, height = SIZES[spec.get("aspect", "landscape")]
    if tiny:
        width, height = width // 2, height // 2
    w, h = int(width * 2), int(height * 2)
    rng = random.Random(spec["seed"])
    font = available_font() or "DejaVu Sans"
    b = Board(w, h, font)
    b.rect("0F2932", 0, 0, w, h)
    if (
        film_id == "last_ferry"
        and (w, h) == (1280, 720)
        and key in ("S01", "S02", "S03", "S04", "S05", "S06", "port", "booth", "lin", "shan")
    ):
        if key in ("S01", "S06", "port"):
            harbour(b, rng, key == "S06")
        elif key in ("S04", "S05"):
            dial(b, key == "S05")
        else:
            booth(b, key in ("S03", "shan"))
    elif spec.get("stage"):
        from .blocking import draw_stage

        draw_stage(b, spec, rng)
    else:
        for i in range(8):
            b.rect("2A5057", 12 + i * w / 8, 0, 1, h)
        for i in range(6):
            b.rect("2A5057", 0, i * h / 6, w, 1)
        x = w // 2
        y = h // 2
        tone = rng.choice(["F0BE74", "7CD9B7", "E99671", "88CCDD"])
        b.disk("244C58", x, y, min(w, h) // 3)
        b.disk("153543", x, y, min(w, h) // 3 - 5)
        b.disk(tone, x - 140, y - 115, 12, move=(276, 0))
        b.label(f"{key}     /     {spec.get('framing', 'BOARD').upper()}", x, y - 65, 28, tone, True, 5)
        for i, line in enumerate(lines(spec.get("slate", ""), max(14, round(w / 26)))):
            b.label(line, x, y + 10 + i * 49, 39, "F7F0DA", True, 5)
    b.rect("0B202A", 0, 0, w, 78, opacity=0.9)
    b.rect("0B202A", 0, h - 69, w, 69, opacity=0.93)
    b.rect("F2AF5E", 34, 34, 13, 13)
    b.label("H3    /    PREVIS", 59, 39, 27, "F2BC72", True, 4)
    number = job.get("take_number", job["variation"] + 1)
    b.label(f"{key[:18]}   ·   TAKE {number:02d}", w - 30, 39, 24, "D9E7E4", True, 6)
    b.label("SIMULATION   /   CPU", 34, h - 35, 21, "94B9BE", False, 4)
    b.label("24 FPS", w - 34, h - 35, 22, "D9E7E4", False, 6)
    total = round(spec.get("length", 1) * 1000 / FPS)
    b.rect("FFC568", -w, h - 5, w, 5, move=(w, 0), period=total)
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        work = Path(d)
        put_text(work / "board.ass", b.text())
        dur = spec.get("length", 1) / FPS
        bg = ["-f", "lavfi", "-i", f"color=c=0x172c39:s={width}x{height}:r={FPS}:d={dur:.9f}"]
        if still:
            ff([*bg, "-vf", "ass=board.ass", "-frames:v", "1", "-update", "1", path.resolve()], cwd=work)
        else:
            # Broadband test ambience, never a music track. Synthetic speech, if requested, is added in post.
            noise = timing_noise(spec, dur)
            ff(
                [
                    *bg,
                    "-f",
                    "lavfi",
                    "-i",
                    noise,
                    "-vf",
                    "ass=board.ass",
                    *ENCODE,
                    *AAC,
                    *PROXY_TAG,
                    "-t",
                    f"{dur:.9f}",
                    path.resolve(),
                ],
                cwd=work,
            )


def timing_noise(spec, duration):
    """Nonmusical Foley cues for clock, crossing and hand-off blocking. No pitched oscillators."""
    seed = spec["seed"] % 2147483600
    start = f"anoisesrc=color=pink:seed={seed}:amplitude=0.11:r=48000:d={duration:.9f}"
    stage = spec.get("stage")
    if not stage:
        return start
    count = 0
    layers = []

    def burst(lo, hi, volume):
        nonlocal count
        count += 1
        layers.append(
            f"anoisesrc=color=white:seed={seed + count}:amplitude=0.35:r=48000:nb_samples=128:d={duration:.9f},"
            f"highpass=f={lo},lowpass=f={hi},volume='{volume}':eval=frame[fx{count}]"
        )

    actors = stage["cast"]
    if stage["hero"] == "watch" and spec["framing"] == "detail":
        # Paired tick and soft return spring at the second-hand advance.
        burst(680, 2200, "1.35*exp(-140*abs(mod(t+0.5,1)-0.5))+0.45*exp(-160*abs(mod(t+0.5,1)-0.55))")
    elif any(a["after"] != a["held"] for a in actors):
        when = (stage["trim"] + 0.52 * stage["span"]) / FPS
        burst(450, 1500, f"1.6*exp(-85*abs(t-{when:.6f}))+0.7*exp(-120*abs(t-{when + 0.082:.6f}))")
    elif any(a["x"] != a["to"] for a in actors):
        times = [(stage["trim"] + p * stage["span"]) / FPS for p in (0.27, 0.69)]
        burst(85, 360, "+".join(f"1.45*exp(-27*abs(t-{t:.6f}))" for t in times))
    elif stage["set"] == "platform" and not actors:
        # Rail rumble recedes into a short pneumatic hiss.
        burst(65, 340, f"0.68*exp(-1.5*abs(t-{duration * 0.36:.6f}))")
        burst(680, 2500, f"0.22*exp(-3.2*abs(t-{duration * 0.74:.6f}))")
    if not layers:
        return start + ",lowpass=f=750,volume=0.64"
    mix = "".join(f"[fx{i + 1}]" for i in range(count))
    return ";".join(
        [
            start + ",lowpass=f=750,volume=0.55[air]",
            *layers,
            f"[air]{mix}amix=inputs={count + 1}:duration=first:normalize=0",
        ]
    )
