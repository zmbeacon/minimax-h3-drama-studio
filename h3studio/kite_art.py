"""Original flat-colour illustrations for the mountain station demonstration.

All artwork is built locally from geometry. No fonts, images, sounds or weights are
fetched. Each isolated plane is also a replaceable, ordinary project asset.
"""

from __future__ import annotations

import math
import random
import tempfile
from pathlib import Path

from .media import ff
from .previz import Board
from .util import put_text


def color(a, b, t):
    return "".join(
        f"{round(int(a[i : i + 2], 16) * (1 - t) + int(b[i : i + 2], 16) * t):02X}" for i in [0, 2, 4]
    )


def path(b, ink, coords, **kw):
    b.poly(ink, [value for pt in coords for value in pt], **kw)


def line(b, ink, x, y, u, v, width=2, **kw):
    length = max(math.hypot(u - x, v - y), 0.01)
    dx, dy = (v - y) / length * width / 2, (x - u) / length * width / 2
    b.poly(ink, [x + dx, y + dy, u + dx, v + dy, u - dx, v - dy, x - dx, y - dy], **kw)


def wire(b, ink, x, y, u, v, sag, width=2):
    def point(t):
        return x + (u - x) * t, y + (v - y) * t + 4 * sag * t * (1 - t)

    for j in range(25):
        line(b, ink, *point(j / 25), *point((j + 1) / 25), width)


def glow(b, x, y, r, c, scale=1.0):
    for t, a in [(1, 0.05), (0.78, 0.07), (0.56, 0.08), (0.4, 0.13), (0.27, 0.18), (0.15, 0.32)]:
        b.disk(c, x, y, r * t, opacity=a * scale)


def fir(b, rng, x, y, h, c, lit=None):
    width = h * rng.uniform(0.12, 0.21)
    b.rect(c, x - h * 0.018, y - h * 0.86, max(2, h * 0.036), h * 0.87)
    for j in range(6):
        tip = y - h + h * j * 0.108
        bottom = tip + h * (0.26 + j * 0.018)
        w = width * (0.28 + 0.145 * j)
        b.poly(
            c,
            [
                x,
                tip,
                x + w * 0.57,
                tip + h * 0.175,
                x + w * 0.48,
                tip + h * 0.16,
                x + w,
                bottom,
                x + w * 0.48,
                bottom - h * 0.036,
                x + w * 0.53,
                bottom + h * 0.013,
                x,
                bottom - h * 0.03,
                x - w * 0.72,
                bottom,
                x - w * 0.62,
                bottom - h * 0.035,
                x - w,
                bottom,
                x - w * 0.47,
                tip + h * 0.135,
                x - w * 0.55,
                tip + h * 0.14,
            ],
        )
        if lit:
            b.poly(lit, [x, tip, x + w, bottom, x + w * 0.54, bottom - h * 0.08])


def slope(b, rng, pts, ink, trees=0, lit=None):
    path(b, ink, [*pts, (pts[-1][0], 740), (pts[0][0], 740)])
    if trees:
        for (x, y), (u, v) in zip(pts, pts[1:], strict=False):
            for xx in range(x, u, max(3, int(trees / 9))):
                f = (xx - x) / (u - x)
                fir(b, rng, xx, y + (v - y) * f + 9, rng.uniform(0.38, 1.15) * trees, ink, lit)


def sky(b, rng):
    # Upper atmosphere and coral afterglow.
    stops = [
        (0, "102C4A"),
        (125, "255577"),
        (230, "75869B"),
        (304, "E09C87"),
        (390, "FFCA82"),
        (720, "E69777"),
    ]
    for (y, a), (end, c) in zip(stops, stops[1:], strict=False):
        for j in range(y, end, 4):
            b.rect(color(a, c, (j - y) / (end - y)), 0, j, 1280, 5)
    for _ in range(160):
        x, y = rng.randrange(1280), rng.randrange(235)
        b.disk("FFE6B2", x, y, rng.choice([1, 1, 1, 2]), opacity=rng.uniform(0.36, 0.87))
    for x, y in [(238, 106), (428, 163), (953, 44), (1121, 145), (524, 103)]:
        b.poly(
            "FFF5CF",
            [
                x,
                y - 7,
                x + 1,
                y - 1,
                x + 6,
                y,
                x + 1,
                y + 1,
                x,
                y + 7,
                x - 1,
                y + 1,
                x - 6,
                y,
                x - 1,
                y - 1,
            ],
        )
    glow(b, 828, 273, 226, "FEA559", 0.67)
    b.disk("FFD590", 828, 273, 78)
    b.disk("FFF3C6", 828, 272, 73)
    for x, y, w in [
        (24, 221, 382),
        (501, 260, 292),
        (793, 282, 341),
        (902, 184, 269),
        (96, 324, 196),
        (-50, 141, 240),
        (1097, 241, 309),
    ]:
        b.poly(
            "F8C795",
            [
                x,
                y + 6,
                x + w * 0.4,
                y + 1,
                x + w * 0.48,
                y - 5,
                x + w * 0.7,
                y,
                x + w,
                y + 4,
                x + w * 0.46,
                y + 6,
            ],
            opacity=0.72,
        )
        b.rect("FFE9BC", x + w * 0.21, y + 10, w * 0.46, 2, opacity=0.55)
    # Folded facets on a distant ridge. Each lit face shares the summit and remains fixed across shots.
    summits = [
        (-42, 316),
        (105, 265),
        (226, 352),
        (392, 231),
        (526, 319),
        (612, 276),
        (730, 388),
        (919, 303),
        (1026, 359),
        (1165, 247),
        (1310, 350),
    ]
    path(b, "6F7287", summits + [(1310, 730), (-42, 730)])
    for i in (1, 3, 5, 7, 9):
        (x, y), (u, v), (px, py) = summits[i : i + 2] + [summits[i - 1]]
        b.poly("BC8790", [px, py, x, y, x - 24, y + 58, x - 85, y + 128, px + 11, py + 33])
        b.poly("E6ABA0", [px, py, x, y, x - 59, y + 71, x - 46, y + 45])
        b.poly("385979", [x, y, u, v, u + 6, v + 88, x + 44, y + 71, x + 56, y + 98, x + 6, y + 33])
        b.poly(
            "FBD4AC",
            [
                x,
                y,
                x + 36,
                y + (v - y) * 36 / (u - x) + 2,
                x + 12,
                y + 13,
                x + 15,
                y + 21,
                x - 5,
                y + 12,
                x - 29,
                y + 34,
                x - 19,
                y + 18,
                x - 50,
                y + 29,
            ],
        )
    pts = [
        (-20, 357),
        (119, 348),
        (258, 405),
        (419, 324),
        (517, 346),
        (733, 430),
        (838, 383),
        (933, 370),
        (996, 385),
        (1183, 314),
        (1300, 302),
    ]
    slope(b, rng, pts, "415A73")
    b.poly("4D7083", [330, 408, 419, 325, 570, 406, 490, 384, 548, 427])
    b.poly(
        "395067",
        [0, 385, 230, 463, 498, 480, 781, 443, 894, 428, 1073, 365, 1280, 360, 1280, 718, 0, 718],
    )
    # Lake, reflection and fingers of forested land.
    for y in range(447, 721, 6):
        b.rect(color("96A8AA", "24445A", (y - 447) / 275), 0, y, 1280, 7)
    for _ in range(360):
        y = rng.randint(448, 718)
        x = round(rng.gauss(816, 32 + (y - 443) * 0.55))
        b.rect(
            rng.choice(("FFE2A1", "EF997C", "FFCE83")),
            x,
            y,
            rng.randrange(9, 53),
            rng.randrange(1, 4),
            opacity=rng.uniform(0.23, 0.85),
        )
    for _ in range(170):
        b.rect(
            "D4DEE0", rng.randrange(1280), rng.randint(449, 719), rng.randrange(12, 64), 2, opacity=0.32
        )
    b.poly("2B4558", [0, 393, 316, 439, 440, 486, 682, 526, 318, 515, 0, 527])
    b.poly("213B51", [1280, 408, 975, 458, 889, 478, 1084, 484, 974, 509, 1280, 496])
    b.poly("273F54", [0, 459, 215, 542, 510, 556, 732, 614, 0, 633])
    b.poly("213448", [1280, 491, 1147, 501, 907, 558, 1042, 567, 744, 631, 1280, 609])


def station(b, rng):
    c = "132B3A"
    slope(
        b,
        rng,
        [
            (-15, 382),
            (106, 462),
            (203, 448),
            (325, 471),
            (489, 482),
            (697, 578),
            (834, 631),
            (997, 655),
            (1310, 710),
        ],
        "1F4050",
        69,
        "38505A",
    )
    slope(
        b,
        rng,
        [(-15, 536), (92, 509), (202, 487), (398, 498), (553, 526), (742, 650), (977, 705), (1300, 726)],
        "152B39",
    )
    for x, y, h in [(25, 543, 289), (100, 509, 171), (612, 571, 111), (665, 596, 130), (521, 532, 184)]:
        fir(b, rng, x, y, h, "102330", "274656")
    # Timber house, glass enclosure, service balcony.
    b.poly("53383A", [127, 372, 331, 369, 331, 493, 127, 516])
    b.poly("312F39", [330, 352, 469, 381, 469, 505, 330, 493])
    b.poly("B56843", [131, 371, 320, 359, 321, 387, 131, 399])
    b.poly("253442", [111, 383, 186, 318, 399, 315, 482, 375, 330, 369])
    b.poly("182737", [112, 382, 322, 367, 395, 313, 190, 316])
    b.poly("92473D", [320, 368, 396, 311, 485, 375])
    line(b, "FFA95C", 104, 382, 329, 366, 7)
    line(b, "FFCA73", 315, 370, 396, 309, 5)
    line(b, "DF8442", 393, 309, 483, 378, 5)
    b.rect(c, 207, 273, 26, 59)
    b.rect("E19A63", 226, 270, 9, 59)
    b.rect("122632", 202, 265, 39, 13)
    for n in range(9):
        xx = 141 + 20 * n
        y = 400 - n * 1.5
        b.rect("1C2B31", xx - 3, y - 4, 20, 58)
        b.rect("FAA255", xx, y, 14, 47)
        b.rect("FFDB72", xx, y + 7, 14, 30)
        b.rect("FFE7A6", xx + 2, y + 9, 9, 20)
        b.rect("422B26", xx, y + 9, 14, 3)
        if n % 3 == 0:
            glow(b, xx + 7, y + 26, 73, "FF9836", 0.8)
    b.rect("0C202B", 367, 406, 42, 91)
    b.rect("F7AB4A", 371, 406, 34, 83)
    b.rect("FFE79E", 376, 411, 23, 74)
    b.rect("D8843A", 375, 451, 26, 4)
    b.label("07", 390, 382, 22, "FFD982", True, 5)
    glow(b, 390, 445, 95, "FC9345")
    b.rect("94604B", 426, 387, 27, 38)
    b.rect("FFB650", 429, 390, 20, 30)
    b.rect("663E35", 438, 390, 3, 30)
    for x in range(99, 493, 39):
        line(b, c, x, 505, x, 469, 4)
    line(b, "10212B", 92, 470, 487, 468, 4)
    line(b, "10212B", 86, 507, 490, 511, 10)
    line(b, "DE9552", 86, 501, 490, 505, 3)
    b.poly("634943", [364, 532, 411, 502, 493, 515, 520, 538, 460, 531, 466, 550, 384, 555])
    for i in range(7):
        line(b, "AA6A48", 394 + 10 * i, 510 + i * 7, 460 + 14 * i, 512 + i * 7, 3)
    # Radio tower.
    for x in (461, 525):
        line(b, c, x, 377, 495, 105, 6)
    for j in range(8):
        y = 357 - 29 * j
        w = 30 - j * 3
        line(b, c, 495 - w, y, 495 + w - 3, y - 29, 3)
        line(b, c, 495 + w, y, 495 - w + 3, y - 29, 3)
        line(b, c, 495 - w, y, 495 + w, y, 3)
    b.rect(c, 491, 51, 7, 99)
    for y, w in [(88, 32), (116, 22), (166, 48), (220, 52)]:
        b.rect(c, 497 - w, y, w * 2, 5)
    b.rect("F05D3E", 490, 65, 10, 12)
    b.disk("FFFCD4", 495, 65, 5)
    glow(b, 495, 65, 35, "FF4925")
    for x, y in [(572, 436), (1015, 651)]:
        line(b, c, x, y - 120, x, y + 55, 6)
        b.rect(c, x - 25, y - 116, 50, 5)
    wire(b, c, 0, 224, 495, 147, 73, 2)
    wire(b, c, 495, 147, 572, 324, 18, 2)
    wire(b, c, 572, 324, 1015, 541, 52, 2)
    wire(b, c, 572, 336, 1015, 550, 67, 1)
    wire(b, c, 1015, 541, 1295, 498, 27, 2)
    for _ in range(32):
        x = rng.randrange(544, 744)
        y = rng.randint(626, 704)
        line(b, "335467", x, y, x + rng.randint(4, 28), y + 3, 2)


def forest(b, rng):
    for x, y, h in [
        (8, 758, 602),
        (95, 748, 335),
        (227, 743, 176),
        (1234, 750, 452),
        (1172, 754, 313),
        (1288, 760, 622),
        (1115, 741, 166),
        (1060, 737, 122),
    ]:
        fir(b, rng, x, y, h, "0C1E2C", "1B3341")
    slope(
        b,
        rng,
        [(-20, 620), (156, 667), (363, 697), (668, 705), (898, 702), (1190, 634), (1305, 605)],
        "0B1C27",
        33,
    )
    for _ in range(15):
        x, y = rng.choice((rng.randint(43, 248), rng.randint(987, 1220))), rng.randint(536, 712)
        b.disk("FBC069", x, y, 2)
        glow(b, x, y, 14, "F59B4C")


def kite(b, rng):
    # A folded swallow with cotton-line tails, centred on its red wings.
    b.draw("9F3031", "m 236 210 b 284 321 97 302 166 441 b 124 331 292 325 245 207")
    b.draw("F69252", "m 242 211 b 282 320 121 312 169 417 b 142 322 315 325 252 212")
    b.draw("C04238", "m 220 228 b 244 271 168 312 85 310 b 166 329 245 283 227 222")
    b.poly(
        "8E252F",
        [
            2,
            35,
            88,
            59,
            211,
            90,
            336,
            38,
            488,
            20,
            432,
            91,
            372,
            164,
            284,
            197,
            228,
            246,
            153,
            195,
            113,
            155,
        ],
    )
    b.poly("F95835", [4, 36, 212, 91, 226, 228, 138, 166])
    b.poly("F9773B", [213, 91, 340, 37, 487, 20, 229, 229])
    b.poly("982532", [4, 36, 210, 155, 123, 153])
    b.poly("E73626", [227, 206, 337, 87, 487, 21, 366, 155])
    b.poly("FFA655", [36, 53, 171, 104, 199, 170])
    b.poly("F69B40", [344, 47, 472, 27, 243, 149])
    b.poly("FECB72", [155, 144, 213, 94, 272, 142, 228, 210])
    b.poly("9F2132", [226, 217, 211, 90, 274, 145])
    b.poly("FFCE77", [4, 36, 210, 89, 341, 35, 488, 20, 341, 43, 210, 98])
    b.poly("FEE1A8", [216, 94, 222, 151, 237, 178, 215, 173, 204, 146])
    b.disk("FFEB95", 156, 116, 20)
    b.disk("FFEB95", 295, 107, 20)
    b.disk("6E2930", 160, 117, 11)
    b.disk("6E2930", 290, 106, 11)
    line(b, "60252A", 212, 68, 232, 248, 4)
    b.disk("FFDA74", 234, 252, 10)
    b.rect("8E3431", 224, 249, 20, 3)


def draw_plane(name, painter, size, output, font, scale=1):
    """Render one ASS illustration to straight alpha, including translucent glows."""
    w, h = size
    b = Board(w, h, font or "Arial")
    painter(b, random.Random("h3-studio/kite/" + name))
    terms = ":".join(f"{c}='clip({c}(X,Y)*255/max(1,alpha(X,Y)),0,255)'" for c in "rgb")
    graph = "ass=plate.ass:alpha=1,format=gbrap,geq=" + terms + ":a='alpha(X,Y)':i=nearest,format=rgba"
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        put_text(Path(folder) / "plate.ass", b.text())
        ff(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c=black@0:s={w * scale}x{h * scale}:r=1:d=1,format=rgba",
                "-vf",
                graph,
                "-frames:v",
                "1",
                "-update",
                "1",
                output.resolve(),
            ],
            cwd=folder,
        )


def window(b, rng):
    """Pine window frame with a brass wind gauge, curtains and foreground desk."""
    dark = "122434"
    b.rect("392F36", 0, 0, 1280, 61)
    b.rect("965342", 0, 49, 1280, 10)
    b.rect(dark, 0, 0, 1280, 44)
    b.rect(dark, 0, 0, 116, 720)
    b.rect(dark, 1180, 0, 103, 720)
    for x in (172, 967, 1137):
        b.rect("1D2634", x, 44, 28, 609)
        b.rect("845145", x + 21, 58, 6, 562)
        b.rect("CF8B57", x + 21, 58, 2, 554)
    b.rect("1D2634", 95, 172, 1122, 19)
    b.rect("945848", 95, 186, 1122, 4)
    b.poly("FFE3AF", [574, 63, 637, 63, 249, 558, 188, 558], opacity=0.11)
    b.poly("FFE3AF", [665, 63, 681, 63, 301, 558, 277, 558], opacity=0.12)
    b.poly("FDC573", [1011, 63, 1127, 63, 753, 558, 651, 558], opacity=0.09)
    b.rect("263443", 0, 572, 1280, 162)
    b.rect("A65B44", 0, 563, 1280, 13)
    b.rect("E19458", 0, 563, 1280, 3)
    b.poly("422E36", [0, 616, 1280, 616, 1280, 720, 0, 720])
    b.rect("D59257", 0, 618, 1280, 3)
    for _ in range(25):
        b.rect(
            "925143",
            rng.randint(66, 1207),
            rng.randint(623, 718),
            rng.randrange(12, 168),
            2,
            opacity=0.55,
        )
    for x in (120, 1092):
        b.draw(
            "122536",
            f"m {x - 89} 0 l {x + 86} 0 b {x + 73} 262 {x - 27} 342 {x + 4} 525 l {x + 41} 609 {x - 98} 609",
        )
        b.draw(
            "24404E",
            f"m {x - 46} 0 l {x + 61} 0 b {x + 66} 212 {x - 32} 293 {x - 12} 495 l {x + 12} 576 {x - 41} 609",
        )
        b.draw(
            "1B3140",
            f"m {x - 32} 0 l {x + 24} 0 b {x + 1} 245 {x - 61} 288 {x - 30} 487 l {x - 18} 573 {x - 48} 609",
        )
    # Small dial in the upper window corner.
    b.disk("11232F", 1005, 143, 74)
    b.disk("B87946", 1005, 143, 65)
    b.disk("F7D299", 1005, 143, 60)
    for j in range(33):
        t = math.pi * (0.8 + 1.4 * j / 32)
        r = 41 if j % 4 else 34
        line(
            b,
            "793F32",
            1005 + r * math.cos(t),
            143 + r * math.sin(t),
            1005 + 51 * math.cos(t),
            143 + 51 * math.sin(t),
            2,
        )
    b.label("m/s", 1005, 166, 16, "713E28", True, 5)
    line(b, "B8372B", 1005, 143, 968, 168, 5)
    b.disk("261F26", 1005, 143, 6)


def ahe(b, rng, closed=False):
    # Three-quarter profile, turned toward the valley.
    b.draw("122237", "m 40 717 b 63 522 125 467 252 394 l 173 252 369 245 352 531 515 596 555 720")
    b.draw("B65D45", "m 244 332 l 374 304 355 460 301 544 207 494 244 432")
    b.poly("773A39", [233, 392, 260, 327, 378, 379, 355, 466, 274, 454])
    b.draw(
        "FEBA78",
        "m 272 131 b 307 90 416 76 448 151 b 467 193 450 211 458 241 l 480 279 b 486 290 477 296 457 298 l 457 310 465 321 454 330 458 344 444 358 b 442 415 413 423 380 412 b 327 396 281 377 251 331 l 203 168",
    )
    b.draw("D77A54", "m 217 175 l 312 123 335 224 307 287 338 365 407 417 357 407 291 379 208 335")
    b.draw("F69562", "m 398 262 l 425 270 441 292 411 291 384 277")
    b.poly("FFD491", [447, 201, 459, 239, 481, 286, 457, 297, 461, 285, 450, 280])
    b.poly("9A4635", [449, 292, 459, 297, 449, 300, 439, 296])
    b.draw("8D3636", "m 418 324 b 430 329 444 315 457 313 l 464 320 449 325 435 326")
    b.draw("DA6449", "m 425 326 l 454 326 457 332 445 339")
    b.draw("5A3534", "m 387 214 b 411 201 423 198 446 205 l 449 211 421 212 390 222")
    if closed:
        b.draw("252538", "m 385 236 b 409 258 434 237 442 235 b 435 247 416 257 385 236")
    else:
        b.draw("FFEBC0", "m 392 238 b 416 229 429 231 442 240 b 422 253 406 250 392 238")
        b.disk("483035", 425, 239, 10)
        b.disk("171F2C", 428, 239, 6)
        b.disk("FFF2BE", 430, 235, 3)
        b.draw("222335", "m 381 227 b 398 235 418 217 443 239 b 421 231 403 242 393 238")
    for x, y in [(378, 262), (387, 269), (395, 263), (404, 271)]:
        b.disk("B86B51", x, y, 2)
    # Windswept bob, uneven fringe and sunlit edge.
    b.draw(
        "F7AC62", "m 110 340 b 85 190 104 55 284 42 b 376 36 455 77 473 182 l 426 146 302 128 157 328"
    )
    b.draw(
        "122334",
        "m 153 88 b 228 30 385 22 445 130 l 474 190 408 149 430 190 371 159 384 204 348 182 b 353 230 312 253 324 311 l 297 278 b 263 347 274 402 339 426 l 282 424 294 440 b 218 447 139 399 100 422 l 116 398 75 408 b 92 297 33 199 153 88",
    )
    b.draw(
        "233B4A", "m 120 177 b 178 58 324 14 412 111 b 288 58 178 148 165 255 l 171 196 136 277 146 177"
    )
    b.draw("283E50", "m 125 228 b 151 328 114 383 89 397 b 146 369 147 302 125 228")
    b.draw("152736", "m 128 161 b 93 42 3 168 42 235 l 59 287 42 390 23 423 b 192 420 160 275 160 205")
    b.draw(
        "233949",
        "m 40 185 b 34 102 105 94 129 158 b 84 129 62 177 68 243 b 58 285 96 364 36 404 b 67 346 31 262 40 185",
    )
    b.draw("D4583D", "m 95 124 b 112 146 128 148 146 149 l 138 189 119 198 92 168")
    b.poly("F59145", [100, 141, 133, 159, 136, 177, 100, 153])
    b.draw("D67451", "m 289 254 b 246 225 240 303 272 316 l 305 327 307 286")
    b.draw("8A443F", "m 264 291 b 252 251 284 247 292 280 b 268 266 273 289 285 302")
    b.disk("F7BA50", 284, 322, 8)
    b.disk("FFE59D", 286, 320, 4)
    b.draw("D5915A", "m 224 68 b 317 15 413 69 449 132 b 387 63 319 45 224 68")
    # Saffron wool scarf and enamel field coat.
    b.draw("B24035", "m 133 436 b 166 402 213 417 287 443 l 394 423 445 470 430 566 180 583 110 491")
    b.poly("F4733D", [126, 443, 217, 439, 291, 477, 390, 429, 427, 467, 388, 524, 266, 528])
    b.poly("FFAA50", [140, 429, 194, 430, 281, 459, 393, 424, 407, 439, 284, 478, 207, 448])
    b.poly(
        "A53332",
        [135, 469, 234, 494, 333, 510, 411, 477, 438, 503, 379, 536, 460, 696, 329, 716, 282, 555],
    )
    b.poly("F67538", [341, 524, 412, 504, 483, 710, 383, 711])
    b.draw("1E4754", "m 1 720 b 66 493 137 468 177 486 l 326 558 397 720")
    b.poly("316977", [47, 633, 114, 506, 160, 484, 316, 549, 227, 553, 98, 645])
    b.poly("172F41", [108, 720, 184, 569, 291, 559, 261, 615, 300, 720])
    b.poly("558E90", [39, 720, 82, 630, 120, 573, 95, 699, 166, 602, 115, 720])
    line(b, "E0AD5B", 321, 560, 383, 720, 5)
    b.disk("EBA84B", 208, 587, 9)


def blinkA(b, rng):
    ahe(b, rng, closed=True)


def gulan(b, rng):
    """The keeper. Silver hair, round glasses and an ochre storm coat."""
    b.draw("152A34", "m 39 720 b 65 593 209 507 254 466 l 234 258 514 272 467 484 632 720")
    b.draw("AD553E", "m 242 345 l 406 272 444 448 387 534 235 543")
    b.poly("76353A", [236, 462, 257, 347, 400, 298, 318, 412])
    b.draw(
        "D58A59",
        "m 357 115 b 274 68 127 104 139 224 l 150 250 146 278 101 330 114 342 140 347 132 366 148 383 140 403 157 429 b 170 461 226 445 280 416 l 369 339 392 248",
    )
    b.draw(
        "F5B775",
        "m 167 151 b 122 205 155 213 151 259 l 143 283 101 330 118 336 184 309 229 328 222 258 275 199",
    )
    b.poly("81403C", [123, 344, 145, 337, 161, 333, 175, 343, 153, 341, 144, 348])
    b.poly("7F3A3B", [151, 399, 225, 370, 292, 321, 290, 375, 200, 437, 170, 431])
    b.draw(
        "9A6151", "m 143 400 b 181 411 211 403 244 375 l 313 292 294 379 260 411 204 446 175 447 151 431"
    )
    b.draw("1B3040", "m 134 365 b 166 337 217 340 238 370 b 217 363 186 361 153 369 l 117 380")
    b.draw("522F33", "m 135 374 b 163 381 177 371 190 367 b 174 381 161 385 139 381")
    b.draw("313B44", "m 151 236 b 173 220 217 224 224 245 b 212 240 183 233 155 244")
    b.draw("FFE6B0", "m 148 268 b 167 254 195 252 213 271 b 194 276 163 281 148 268")
    b.disk("393438", 168, 267, 10)
    b.disk("142339", 165, 267, 7)
    b.disk("FFF8D6", 161, 264, 3)
    b.draw("142B36", "m 148 270 b 157 254 193 247 223 268 b 204 265 178 253 148 270")
    line(b, "AE644C", 210, 271, 224, 279, 2)
    line(b, "AD624B", 198, 289, 214, 285, 2)
    b.draw(
        "394554",
        "m 102 163 b 113 66 395 2 455 228 b 465 273 423 352 382 397 l 328 339 309 302 281 336 266 202 146 209",
    )
    b.draw("A39A87", "m 261 187 l 311 239 327 306 294 322 273 269")
    b.draw("C3AD8E", "m 277 236 b 295 239 287 301 306 321 b 286 308 276 271 277 236")
    for i in range(6):
        b.poly(
            "DDD0AB",
            [
                380 + i * 7,
                259 - i * 3,
                395 + i * 6,
                241 - i * 3,
                383 + i * 6,
                266 - i * 2,
                369 + i * 6,
                288,
            ],
        )
    b.draw("DC895A", "m 295 293 b 342 221 398 329 320 363 l 299 357 285 272")
    b.draw("9F5342", "m 315 346 b 339 324 307 300 322 292 b 348 278 360 319 315 346")
    # Wire glasses: two rims and temples.
    for x, y, r in [(172, 275, 49), (124, 270, 37)]:
        rx = r if r == 49 else 13
        for j in range(42):
            t = j * math.pi / 21
            u = (j + 1) * math.pi / 21
            line(
                b,
                "29313A",
                x + rx * math.cos(t),
                y + r * math.sin(t),
                x + rx * math.cos(u),
                y + r * math.sin(u),
                5,
            )
            b.disk("29313A", x + rx * math.cos(t), y + r * math.sin(t), 2.2)
    line(b, "452F31", 216, 260, 318, 270, 6)
    line(b, "DC9955", 218, 257, 323, 267, 2)
    line(b, "FFE0A0", 137, 268, 155, 238, 3)
    # Wool cap.
    b.draw("284853", "m 112 176 b 144 36 225 -4 368 60 b 449 96 495 155 430 242 l 170 188")
    b.draw("386677", "m 120 172 b 160 38 252 16 355 58 b 238 27 199 127 209 154")
    b.draw("426779", "m 259 138 b 279 82 310 66 334 63 b 290 64 297 116 300 148")
    b.draw("152B38", "m 91 131 b 203 99 351 111 456 171 l 436 263 b 314 192 208 169 89 210")
    b.draw("214251", "m 101 147 b 218 109 336 138 446 183 l 431 234 b 330 173 212 155 96 190")
    for i in range(22):
        x = 116 + 14 * i
        y = 125 + 0.00095 * (x - 196) ** 2
        line(b, "325366", x, y + 16, x - 10, y + 55, 4)
    b.poly("CE7942", [192, 121, 237, 122, 232, 187, 183, 185])
    b.poly("FFCF70", [199, 156, 214, 136, 222, 158, 210, 149])
    # Thick turned collar.
    b.draw("102837", "m 166 488 l 256 492 409 381 477 387 503 476 569 589 282 626")
    b.poly("295264", [165, 496, 260, 481, 417, 395, 475, 414, 346, 479, 271, 526])
    b.poly("E6914F", [375, 437, 459, 391, 521, 461, 516, 512, 585, 558, 643, 720, 278, 720, 287, 548])
    b.poly("AC553A", [461, 419, 493, 431, 518, 471, 449, 498, 417, 545, 456, 532, 361, 648, 361, 581])
    b.poly("EEA350", [158, 503, 213, 489, 256, 500, 235, 580, 248, 715, 143, 720])
    b.poly("A85B3E", [256, 500, 347, 475, 442, 434, 390, 498, 308, 532, 272, 585, 246, 720, 235, 587])
    b.draw("924436", "m 479 508 b 546 441 626 597 642 719 l 351 723 389 618")
    b.draw("DD743A", "m 384 720 b 472 444 559 478 594 549 l 632 616 534 589 480 629 506 630 446 720")
    line(b, "E5AA57", 210, 530, 183, 720, 7)
    b.disk("3D3C47", 277, 609, 11)
    b.disk("FFBE59", 274, 607, 4)
    b.poly("FFE298", [375, 437, 463, 390, 500, 431, 454, 411])


def radio(b, rng):
    # Field receiver with bakelite dials and a lamp.
    b.rect("121F2B", 34, 105, 407, 130)
    b.rect("894733", 39, 111, 392, 111)
    b.rect("BF7449", 45, 118, 383, 93)
    b.rect("553232", 63, 127, 164, 72)
    for i in range(12):
        b.rect("9A573E", 69 + 13 * i, 128, 5, 70)
    b.rect("253438", 236, 126, 134, 37)
    b.rect("F49434", 242, 131, 121, 25)
    b.rect("FFDA79", 245, 135, 114, 17)
    for j in range(23):
        b.rect("874630", 251 + 4.6 * j, 135, 1, 11 if j % 4 == 0 else 6)
    b.rect("A12F2D", 314, 133, 3, 21)
    glow(b, 303, 142, 80, "FFA646", 0.56)
    for x in (254, 289, 326, 354, 402):
        y, r = (185, 13) if x < 400 else (161, 24)
        b.disk("25232A", x, y, r)
        b.disk("493936", x, y, r - 4)
        line(b, "FEE1A4", x + 2, y - 1, x + r * 0.6, y - r * 0.6, 3)
    line(b, "E39751", 40, 107, 431, 107, 4)
    line(b, "1B2A35", 118, 105, 59, 3, 4)
    b.disk("B27154", 58, 6, 5)
    b.disk("FED767", 389, 196, 5)
    glow(b, 389, 196, 39, "FD9940")


HOMES = [(510, 410, 1.0), (805, 348, 0.84), (1000, 274, 0.67)]


def valley(b, rng):
    """A second lens on the lake. The three cabins and light plates share a projection."""
    b.poly("17303F", [-5, 440, 136, 384, 238, 375, 439, 409, 605, 443, 678, 469, 551, 490, 0, 496])
    b.poly("1F394A", [1280, 187, 935, 254, 827, 306, 713, 344, 674, 361, 851, 387, 972, 375, 1281, 372])
    b.poly("153246", [1280, 209, 1031, 245, 929, 294, 1119, 301, 1148, 322, 974, 356, 1280, 367])
    for x, y, scale in HOMES:
        for _ in range(11):
            k = rng.choice((-1, 1))
            fir(
                b,
                rng,
                x + k * rng.randint(53, 138) * scale,
                y + rng.randint(-14, 8) * scale,
                rng.randrange(48, 139) * scale,
                "142D3A",
                "275165",
            )
        b.poly(
            "544348",
            [
                x - 56 * scale,
                y - 44 * scale,
                x + 52 * scale,
                y - 44 * scale,
                x + 46 * scale,
                y + 8 * scale,
                x - 55 * scale,
                y + 8 * scale,
            ],
        )
        b.poly(
            "363340",
            [
                x + 14 * scale,
                y - 37 * scale,
                x + 42 * scale,
                y - 61 * scale,
                x + 67 * scale,
                y - 39 * scale,
                x + 67 * scale,
                y + 6 * scale,
                x + 14 * scale,
                y + 6 * scale,
            ],
        )
        b.poly(
            "193447",
            [
                x - 74 * scale,
                y - 35 * scale,
                x - 49 * scale,
                y - 69 * scale,
                x + 41 * scale,
                y - 69 * scale,
                x + 13 * scale,
                y - 35 * scale,
            ],
        )
        line(b, "AB7052", x - 72 * scale, y - 36 * scale, x + 13 * scale, y - 36 * scale, 4)
        line(b, "C38357", x + 13 * scale, y - 36 * scale, x + 41 * scale, y - 69 * scale, 4)
        line(b, "9B6347", x + 41 * scale, y - 69 * scale, x + 77 * scale, y - 36 * scale, 5)
        b.rect("112431", x - 37 * scale, y - 30 * scale, 34 * scale, 26 * scale)
        b.rect("142930", x + 27 * scale, y - 37 * scale, 25 * scale, 42 * scale)
        b.rect("112131", x - 93 * scale, y + 7 * scale, 183 * scale, 6 * scale)
        b.rect("172B34", x - 33 * scale, y - 76 * scale, 13 * scale, 26 * scale)
    slope(
        b,
        rng,
        [(-20, 306), (172, 426), (281, 514), (623, 653), (918, 641), (1103, 622), (1300, 516)],
        "0F2432",
        90,
    )
    fir(b, rng, 31, 547, 510, "0D202F", "214254")
    fir(b, rng, 1200, 679, 264, "0A1E2B", "102839")
    for x in (312, 363, 442, 504, 810, 993):
        fir(b, rng, x, rng.randrange(660, 753), rng.randint(77, 138), "0D1F2F")


def light(index):
    def painter(b, rng):
        x, y, s = HOMES[index]
        glow(b, x - 7 * s, y - 15 * s, 182 * s, "FF8861", 0.84)
        for x1, w in [(-34, 29), (27, 23)]:
            b.rect("FF8738", x + x1 * s, y - 28 * s, w * s, 23 * s)
            b.rect("FFDF78", x + (x1 + 1) * s, y - 26 * s, (w - 2) * s, 20 * s)
            b.rect("FFF0AD", x + (x1 + 3) * s, y - 24 * s, (w - 6) * s, 15 * s)
            b.rect("A45832", x + (x1 + w / 2) * s, y - 29 * s, 2, 23 * s)
        glow(b, x - 17 * s, y - 20 * s, 92 * s, "FFC34B", 1.2)
        for j in range(18):
            b.rect(
                "FFC967",
                x + rng.randint(-42, 14),
                y + 22 + 4 * j,
                rng.randint(5, 47),
                rng.randint(1, 4),
                opacity=rng.uniform(0.19, 0.69),
            )

    return painter


def title(b, rng):
    x = 154
    b.rect("FFD99A", x + 9, 24, 70, 3)
    b.label("07", x + 89, 25, 19, "FFDF9B", True, 4)
    b.rect("FFD99A", x + 119, 24, 74, 3)
    b.label(
        "风 停 以 后" if b.font != "Arial" else "AFTER THE WIND",
        250,
        85,
        73 if b.font != "Arial" else 49,
        "FFF9DC",
        True,
        5,
        extra=r"\bord1\3c&H5B4232&",
    )
    if b.font != "Arial":
        b.label("A F T E R   T H E   W I N D", 250, 146, 23, "FFE7B9", False, 5)


def logbook(b, rng):
    for y in range(0, 720, 80):
        b.rect(rng.choice(("472E32", "4B2F32", "422E34")), 0, y, 1280, 80)
        b.rect("281E29", 0, y, 1280, 4)
        for _ in range(25):
            b.rect(
                "B76749",
                rng.randrange(1220),
                y + rng.randrange(78),
                rng.randrange(30, 233),
                rng.randint(1, 3),
                opacity=0.16,
            )
    glow(b, 512, 319, 620, "FFA947", 0.76)
    # Offset blue cover and pages.
    b.rect("211E26", 134, 110, 956, 554)
    b.rect("213544", 119, 80, 952, 558)
    b.rect("2F5258", 119, 75, 951, 557)
    b.rect("A07358", 141, 98, 904, 509)
    b.rect("D0A271", 141, 93, 902, 503)
    b.rect("F5D498", 144, 88, 900, 502)
    for y in range(590, 607, 4):
        b.rect("77513F", 153, y, 891, 1)
    b.poly("FADFA0", [152, 71, 512, 70, 586, 87, 586, 589, 514, 564, 152, 564])
    b.poly("FFE5AC", [585, 86, 671, 69, 1041, 69, 1040, 562, 648, 566, 585, 587])
    b.poly("C98B55", [539, 81, 590, 88, 590, 587, 560, 573])
    b.poly("E8B875", [590, 87, 628, 78, 605, 578, 590, 587])
    b.rect("77453B", 585, 86, 4, 502)
    b.poly("BB4C31", [603, 391, 621, 391, 623, 656, 611, 642, 600, 656])
    english = b.font == "Arial"
    ink = "273744"
    b.label("STATION     /    07" if english else "七 号 气 象 站", 201, 116, 29, ink, True)
    b.label("DAILY OBSERVATIONS", 202, 165, 16, "815339", True)
    b.label("NIGHT LOG" if english else "夜 间 记 录", 670, 116, 36, ink, True)
    b.label("NIGHT   /   FIELD NOTES", 673, 170, 16, "9A5535", True)
    b.rect("935938", 194, 196, 307, 3)
    b.rect("935938", 659, 196, 323, 3)
    rows = [
        ("18 : 00", "14.1°", "3.7"),
        ("18 : 15", "13.8°", "2.6"),
        ("18 : 30", "13.4°", "1.2"),
        ("18 : 45", "13.2°", "0.0"),
    ]
    for n, (t, c, s) in enumerate(rows):
        y = 227 + 48 * n
        b.label(t, 197, y, 24, ink)
        b.label(c, 350, y, 23, ink)
        b.label(s, 451, y, 23, ink)
        b.rect("CB9861", 193, y + 34, 309, 2)
    b.label("m / s", 452, 435, 19, "7D4436", True)
    b.label("18 : 45", 670, 229, 33, ink, True)
    b.label("CALM" if english else "风 停", 870, 226, 30, ink, True)
    for y in range(286, 536, 54):
        b.rect("D1A170", 663, y, 323, 2)
    # Part of a coffee cup and its enamel rim.
    b.disk("282331", 1156, 63, 141)
    b.disk("225361", 1137, 48, 137)
    b.disk("EFCC82", 1137, 48, 128)
    b.disk("F3D99C", 1137, 48, 121)
    b.disk("713B2E", 1137, 48, 108)
    b.disk("49262D", 1129, 45, 99)
    b.draw("B0704A", "m 1118 128 b 1176 125 1211 94 1228 45 b 1217 110 1178 139 1118 128")


def entry(b, rng):
    ink = "2B4247"
    if b.font == "Arial":
        b.label("Three lights below.", 670, 306, 30, ink)
        b.label("All safe.", 666, 389, 40, "BE4A35", True)
    else:
        b.label("山 下 亮 了 三 盏 灯", 669, 303, 30, ink)
        b.label("平  安 。", 669, 393, 46, "BB472B", True)
    for i in range(3):
        b.disk("E5973B", 877 + i * 32, 417, 8)
        b.disk("9C462F", 877 + i * 32, 417, 3)


def pencil(b, rng):
    b.poly("482931", [30, 347, 250, 26, 277, 45, 52, 360, 8, 385], opacity=0.33)
    b.poly("F2B165", [217, 12, 247, 31, 45, 326, 8, 353, 13, 309])
    b.poly("C34332", [217, 12, 247, 31, 45, 326, 14, 306])
    b.poly("FF942F", [221, 14, 228, 20, 25, 311, 16, 305])
    b.poly("8C342A", [237, 27, 247, 31, 45, 326, 35, 320])
    b.poly("263440", [13, 325, 29, 337, 8, 353])
    line(b, "C8BA99", 202, 32, 234, 52, 16)
    line(b, "675448", 200, 36, 230, 56, 3)


def mouth_a(b, rng, wide=False):
    if wide:
        b.draw("632A33", "m 417 324 b 439 316 445 321 463 318 l 453 343 b 439 346 435 326 417 324")
        b.draw("C36154", "m 435 331 b 439 330 445 332 454 341 b 443 347 439 337 435 331")
        b.poly("FFE4BA", [426, 323, 462, 318, 460, 324, 438, 326])
    else:
        b.draw("6B2834", "m 419 324 b 435 324 454 319 462 319 l 456 332 435 328")
        b.poly("F5C29A", [425, 324, 460, 320, 456, 323, 444, 325])


def mouth_g(b, rng, wide=False):
    if wide:
        b.draw("55242E", "m 135 374 b 151 374 179 376 195 366 b 179 382 151 394 142 391")
        b.poly("EFC293", [135, 373, 172, 372, 157, 377, 137, 378])
        b.poly("BF6852", [143, 389, 153, 383, 166, 383, 151, 390])
    else:
        b.draw("542734", "m 134 375 b 159 373 170 375 190 367 b 172 377 163 382 140 384")
        b.poly("ECC091", [134, 374, 174, 372, 137, 377])


def plates():
    large = (1280, 720)
    jobs = {
        "sky": (sky, large),
        "station": (station, large),
        "forest": (forest, large),
        "kite": (kite, (500, 450)),
        "title": (title, (500, 180)),
        "window": (window, large),
        "ahe": (ahe, (560, 720)),
        "blinkA": (blinkA, (560, 720)),
        "aheSoft": (mouth_a, (560, 720)),
        "aheStrong": (lambda b, r: mouth_a(b, r, True), (560, 720)),
        "gulanSoft": (mouth_g, (650, 720)),
        "gulanStrong": (lambda b, r: mouth_g(b, r, True), (650, 720)),
        "gulan": (gulan, (650, 720)),
        "radio": (radio, (475, 246)),
        "valley": (valley, large),
        "journal": (logbook, large),
        "entry": (entry, large),
        "pencil": (pencil, (280, 400)),
    }
    for index in range(3):
        jobs[f"lamp{index}"] = (light(index), large)
    return jobs
