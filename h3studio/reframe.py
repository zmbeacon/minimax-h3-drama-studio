"""Make ratio-specific copies of an approved clean picture without changing any take."""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

from . import FPS
from .captions import arrange, burn_copy, burn_filter, check_language
from .diagnostics import scan_picture
from .edit import verify_cut
from .film import CANVAS, Film
from .media import (
    ENCODE,
    LOCAL,
    PROXY_TAG,
    available_font,
    capabilities,
    check_master,
    command,
    ff,
    verdict,
)
from .timeline import cues, srt, vtt
from .util import digest, put_text, read_json, require, save


def crop_path(edl, size, anchors):
    """One change command per keyframe. Only checked numeric values enter expressions."""
    w, h = size
    sw, sh = edl["size"]
    g = math.gcd(w, h)
    xunit, yunit = w // g, h // g
    k = min(sw // xunit, sh // yunit) // 2 * 2
    require(k >= 2, "CROP_SIZE", "画面过小，无法按目标比例裁剪")
    cw, ch = xunit * k, yunit * k
    cmds = []
    points = []
    clips = edl["clips"]
    require(
        isinstance(anchors, dict) and set(anchors) <= {c["shot"] for c in clips},
        "FOCUS",
        "构图文件需以当前剪辑的镜号为键",
    )
    for i, clip in enumerate(clips):
        unit = clip["shot"]
        begin = clip["start"]
        stop = clips[i + 1]["start"] if i + 1 < len(clips) else edl["frames"]
        keys = anchors.get(unit, [[0, 0.5, 0.5]])
        require(isinstance(keys, list) and 0 < len(keys) <= 16, "FOCUS", "每镜需要 1 至 16 个构图点")
        prior = -1
        marks = []
        for point in keys:
            require(isinstance(point, list) and len(point) == 3, "FOCUS", "构图点格式为 [相对帧,x,y]")
            frame, x, y = point
            require(
                type(frame) is int
                and prior < frame < stop - begin
                and (prior >= 0 or frame == 0)
                and all(type(val) in (int, float) and 0 <= val <= 1 for val in (x, y)),
                "FOCUS",
                f"{unit} 构图点从 0 帧开始递增，坐标在 0 到 1 之间，叠化从下一镜起算",
            )
            left = max(0, min(sw - cw, round(x * sw - cw / 2)))
            top = max(0, min(sh - ch, round(y * sh - ch / 2)))
            marks.append((begin + frame, left, top))
            points.append({"shot": unit, "frame": begin + frame, "left": left, "top": top})
            prior = frame
        for j, (n, x, y) in enumerate(marks):
            a, b = str(x), str(y)
            if j + 1 < len(marks):
                end, x1, y1 = marks[j + 1]
                u = f"((n-{n})/{end - n})"
                t = f"{u}*{u}*(3-2*{u})"
                if x1 != x:
                    a = f"{x}+({x1 - x})*{t}"
                if y1 != y:
                    b = f"{y}+({y1 - y})*{t}"
            # Commands run on the first frame at or after their time. Bias by a quarter tick.
            cmds.append(f"{max(0, (n - 0.25) / FPS):.9f} crop@h3 x {a}, crop@h3 y {b};")
    return cw, ch, points, "\n".join(cmds) + "\n"


def _graph(edl, size, fit, focus, work):
    w, h = size
    common = f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
    start = f"[0:v:0]settb=1/{FPS},setpts=N"
    info = {}
    if fit == "cover":
        cw, ch, points, cmds = crop_path(edl, size, focus or {})
        info = {"crop": [cw, ch], "points": points}
        put_text(work / "framing.txt", cmds)
        video = (
            f"{start},sendcmd=filename=framing.txt,crop@h3=w={cw}:h={ch}:x=0:y=0:exact=1,"
            f"scale={w}:{h}:flags=lanczos"
        )
    elif fit == "pad":
        video = f"{start},{common},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x101922"
    else:
        bw, bh = w // 4, h // 4
        video = (
            f"{start},split=2[background][subject];[background]"
            f"scale={bw}:{bh}:force_original_aspect_ratio=increase:force_divisible_by=2,"
            f"crop={bw}:{bh},boxblur=12:2,eq=brightness=-0.12:saturation=0.8,scale={w}:{h},setsar=1[matte];"
            f"[subject]{common},setsar=1[main];[matte][main]overlay=(W-w)/2:(H-h)/2:shortest=1"
        )
    return video + ",setsar=1,format=yuv420p", info


def audio_digest(path):
    text, _ = command(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            *LOCAL,
            "-i",
            path,
            "-map",
            "0:a:0",
            "-c:a",
            "copy",
            "-f",
            "hash",
            "-hash",
            "sha256",
            "-",
        ],
        timeout=1200,
    )
    key = text.strip().removeprefix("SHA256=")
    require(
        len(key) == 64 and all(ch in "0123456789abcdef" for ch in key), "AUDIO_STREAM", "无法核对音频流"
    )
    return key


def reframe(
    db, key, dest, *, aspect, resolution="720p", fit="blur", focus=None, language=None, burn=True
):
    require(
        aspect in CANVAS["720p"] and resolution in CANVAS and fit in ("cover", "blur", "pad"),
        "CANVAS",
        "请指定有效的画幅和填充模式",
    )
    require(
        (focus is None or fit == "cover" and isinstance(focus, dict)),
        "FOCUS",
        "指定构图点时使用 --fit cover 和 JSON 对象",
    )
    dest = Path(dest).resolve()
    require(
        not dest.exists() and not dest.is_relative_to(db.root),
        "EXISTS",
        "画幅副本请选择工程外尚不存在的目录",
    )
    record, source = verify_cut(db, key)
    edl = read_json(source / "timeline.json")
    require(
        not edl.get("burned", "captions.srt" in record["files"]),
        "NEED_CLEAN",
        "先用 edit --sidecar-only 导出无压字画面",
    )
    require(record["technical"] == "PASS", "HOLD", "请处理原剪辑中的技术缺项再改画幅")
    film = Film(db.revision(record["revision"]), db.root)
    require(film.revision == edl["revision"] == record["revision"], "STALE", "原始剪辑与剧本版本不匹配")
    size = CANVAS[resolution][aspect]
    language = language or edl.get("subtitle_lang", "original")
    check_language(film, language)
    lines = cues(edl)
    if language != "original":
        for line in lines:
            line["text"] = film.data["translations"][language][line["shot"]]
    pages, flags, style = arrange(lines, size, film.policy["max_edit_cps"])
    original = source / "film.mp4"
    caps = capabilities("reframe", burn=bool(burn and pages), fit=fit)
    require(caps["ok"], "TOOL_MISSING", f"改画幅缺少 {caps['missing']}")
    audio_hash = audio_digest(original)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ratio-", dir=dest.parent) as td:
        work = Path(td)
        final = work / "picture"
        final.mkdir()
        graph, framing = _graph(edl, size, fit, focus, work)
        if pages:
            put_text(final / "captions.srt", srt(pages))
            put_text(final / "captions.vtt", vtt(pages))
            if burn:
                font = available_font()
                burn_copy(work, pages, font)
                graph += "," + burn_filter(style, font)
        output = final / "film.mp4"
        ff(
            [
                *LOCAL,
                "-i",
                original,
                "-filter_complex",
                graph + "[v]",
                "-map",
                "[v]",
                "-map",
                "0:a:0",
                *ENCODE,
                "-c:a",
                "copy",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                *(PROXY_TAG if record["simulation"] else []),
                "-movflags",
                "+faststart",
                output,
            ],
            timeout=max(600, math.ceil(edl["frames"] * 8 / FPS)),
            cwd=work,
        )
        require(digest(original) == record["files"]["film.mp4"], "CHANGED", "转换期间原剪辑已改变")
        require(audio_digest(output) == audio_hash, "AUDIO_STREAM", "转换后原声音频流已改变")
        report = check_master(
            output, edl["frames"], pages, [], film.policy, expected_measures=0, needs_sound=False
        )
        info = report["media"]
        require(
            (info["width"], info["height"]) == size and info["simulation"] == record["simulation"],
            "CANVAS",
            "目标画幅或来源标记不匹配",
        )
        report["picture"] = scan_picture(output, {**edl, "size": size})
        report["picture"]["source"] = "reframed-output"
        report["issues"] = sorted(set(report["issues"] + flags + report["picture"]["issues"]))
        report["verdict"] = verdict(report["issues"])
        save(final / "qc.json", report)
        data = {
            "format": "h3-reframe-1",
            "cut": key,
            "source_sha256": record["files"]["film.mp4"],
            "audio_stream_sha256": audio_hash,
            "simulation": record["simulation"],
            "frames": edl["frames"],
            "state": record["state"] if report["verdict"] == "PASS" else "HOLD",
            "aspect": aspect,
            "size": size,
            "fit": fit,
            "framing": framing,
            "language": language,
            "burned": bool(pages and burn),
            "issues": report["issues"],
            "files": {p.name: digest(p) for p in final.iterdir()},
        }
        save(final / "framing.json", data)
        require(not dest.exists(), "EXISTS", "画幅副本目录已存在")
        os.rename(final, dest)
    return {**data, "ok": data["state"] != "HOLD", "video": str(dest / "film.mp4"), "submitted": 0}
