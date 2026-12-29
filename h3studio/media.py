"""Local CPU media I/O. All commands receive argument arrays, never shell text."""

from __future__ import annotations

import math
import os
import platform
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from . import FPS, SAMPLE_RATE
from .film import LIMITS
from .util import StudioError, loads, require, staged_file

ENCODE = [
    "-c:v",
    "libx264",
    "-preset",
    "veryfast",
    "-crf",
    "17",
    "-pix_fmt",
    "yuv420p",
    "-threads",
    "4",
    "-video_track_timescale",
    "24000",
]
AAC = ["-c:a", "aac", "-b:a", "160k", "-ar", str(SAMPLE_RATE), "-ac", "2"]
LOCAL = ["-protocol_whitelist", "file,pipe"]
PREVIEW_MARK = "H3 Studio - simulated rehearsal"
PROXY_TAG = ["-metadata", "comment=" + PREVIEW_MARK]


def command(args, *, cwd=None, timeout=300, input_bytes=None):
    exe = shutil.which(str(args[0]))
    require(exe, "TOOL_MISSING", f"缺少 {args[0]}，请先安装或改用可用的执行环境")
    try:
        p = subprocess.run(
            [exe, *map(str, args[1:])],
            capture_output=True,
            cwd=cwd,
            timeout=timeout,
            input=input_bytes,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as e:
        raise StudioError("TIMEOUT", f"{args[0]} 超过 {timeout} 秒") from e
    except OSError as e:
        raise StudioError("PROCESS", f"无法启动 {args[0]} {e}") from e
    err = p.stderr.decode("utf-8", errors="replace")
    require(not p.returncode, "PROCESS", f"{args[0]} 返回 {p.returncode}。{err[-1350:]}")
    return p.stdout.decode("utf-8", errors="replace"), err


def ff(args, *, cwd=None, level="error", timeout=300):
    return command(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-v",
            level,
            "-y",
            "-filter_threads",
            "2",
            "-filter_complex_threads",
            "2",
            *args,
        ],
        cwd=cwd,
        timeout=timeout,
    )[1]


def capabilities(task="edit", *, burn=True, duck=True, rehearsal=True, stems=False, fit=None):
    tools = []
    require(
        task
        in ("plan", "edit", "simulate", "render", "qc", "packet", "layers", "scan", "kite", "reframe"),
        "TASK",
        "未知自检任务",
    )
    if task != "plan":
        tools.extend(("ffmpeg", "ffprobe"))
    versions = {}
    missing = []
    for name in tools:
        try:
            versions[name] = command([name, "-version"], timeout=12)[0].splitlines()[0]
        except (StudioError, IndexError):
            missing.append(name)
    if not missing and tools:
        filters = command(["ffmpeg", "-hide_banner", "-filters"])[0]
        need = ["ebur128"]
        if task != "packet":
            need += ["select", "tile", "scale", "pad"]
        if task in ("simulate", "render"):
            need += ["ass", "color", "anoisesrc", "volume", "highpass", "lowpass", "amix"]
        if task in ("layers", "kite"):
            need += ["overlay", "color", "colorchannelmixer", "fade", "rotate"]
        if task == "kite":
            need += [
                "geq",
                "ass",
                "anoisesrc",
                "bandpass",
                "tremolo",
                "volume",
                "afade",
                "highpass",
                "lowpass",
            ]
        if task == "reframe":
            need += ["blackdetect", "scdet", "freezedetect", "setsar", "setpts", "settb"]
            if burn:
                need.append("subtitles")
            if fit in (None, "blur"):
                need += ["overlay", "boxblur", "eq", "split", "crop"]
            if fit in (None, "cover"):
                need += ["sendcmd", "crop"]
        if task == "scan":
            need += ["fps", "scdet", "silencedetect", "trim", "atrim", "apad", "aresample", "setsar"]
        if task == "edit":
            if stems:
                need.append("asplit")
            need += ["blackdetect", "scdet", "freezedetect", "astats", "ametadata", "asetnsamples"]
            need += [
                "xfade",
                "acrossfade",
                "amix",
                "loudnorm",
                "aresample",
                "afade",
                "alimiter",
                "atempo",
                "tpad",
                "trim",
                "atrim",
                "apad",
                "anullsrc",
                "concat",
                "fade",
                "fps",
            ]
            if burn:
                need.append("subtitles")
            if duck:
                need.append("sidechaincompress")
            if rehearsal:
                need += ["lowpass", "highpass", "tremolo", "asetrate"]
        if task in ("simulate", "render", "edit", "layers", "kite", "reframe"):
            encoders = command(["ffmpeg", "-hide_banner", "-encoders"])[0]
            codecs = ["libx264"]
            if task not in ("reframe", "layers"):
                codecs.append("aac")
            if task == "kite":
                codecs += ["png", "pcm_s16le"]
            if task == "edit" and stems:
                codecs.append("flac")
            missing.extend(e for e in codecs if not re.search(r"\s" + e + r"\s", encoders))
        missing.extend(
            n
            for n in dict.fromkeys(need)
            if not re.search(r"(?m)^\s*[A-Za-z.]{2,4}\s+" + n + r"\s+", filters)
        )
    return {
        "ok": not missing,
        "task": task,
        "missing": missing,
        "tools": versions,
        "platform": platform.system(),
        "python": platform.python_version(),
        "network": False,
        "gpu": False,
    }


def available_font():
    if os.name == "nt":
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for path, font in [
            ("msyh.ttc", "Microsoft YaHei"),
            ("simhei.ttf", "SimHei"),
            ("simsun.ttc", "SimSun"),
        ]:
            if (fonts / path).is_file():
                return font
    if platform.system() == "Darwin" and Path("/System/Library/Fonts/PingFang.ttc").exists():
        return "PingFang SC"
    if shutil.which("fc-list"):
        raw = command(["fc-list", ":lang=zh", "family"])[0]
        for family in (
            "Noto Sans CJK SC",
            "Source Han Sans SC",
            "PingFang SC",
            "WenQuanYi Zen Hei",
            "Noto Sans SC",
        ):
            if family in raw:
                return family
    return None


def _number(s):
    if s is None or s == "N/A":
        return None
    x = float(s)
    return x if math.isfinite(x) else None


def probe(path: Path, count=False):
    require(path.is_file() and path.stat().st_size, "MISSING_MEDIA", f"找不到完整媒体 {path.name}")
    args = ["ffprobe", "-hide_banner", "-v", "error", *LOCAL]
    if count:
        args += ["-count_frames", "-threads", "2"]
    args += [
        "-show_entries",
        "format=duration,format_name:format_tags=comment:stream=codec_type,codec_name,width,height,duration,start_time,nb_read_frames,nb_frames,avg_frame_rate,sample_rate,sample_aspect_ratio,channels:stream_tags=rotate:stream_side_data=rotation",
        "-of",
        "json",
        path.resolve(),
    ]
    text, err = command(args, timeout=900)
    require(not err.strip(), "DECODE", f"{path.name} 解码报错 {err[-300:]}")
    data = loads(text)
    vs = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    audio = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    v = vs[0] if vs else {}
    a = audio[0] if audio else {}
    rate = v.get("avg_frame_rate", "0/0")
    try:
        hz = float(Fraction(rate))
    except (ValueError, ZeroDivisionError):
        hz = 0
    rotation = next(
        (meta["rotation"] for meta in v.get("side_data_list", []) if "rotation" in meta),
        v.get("tags", {}).get("rotate", 0),
    )
    return {
        "width": v.get("width"),
        "height": v.get("height"),
        "rotation": _number(rotation) or 0,
        "sar": v.get("sample_aspect_ratio", "1:1"),
        "video_start": _number(v.get("start_time")),
        "audio_start": _number(a.get("start_time")),
        "video": v.get("codec_name"),
        "audio": a.get("codec_name"),
        "hz": int(a.get("sample_rate", 0)),
        "channels": a.get("channels", 0),
        "v_seconds": _number(v.get("duration")),
        "a_seconds": _number(a.get("duration")),
        "seconds": _number(data.get("format", {}).get("duration")),
        "fps": hz,
        "frames": int(_number(v.get("nb_read_frames" if count else "nb_frames")) or 0),
        "format": data.get("format", {}).get("format_name", "unknown"),
        "simulation": data.get("format", {}).get("tags", {}).get("comment") == PREVIEW_MARK,
    }


def parse_meter(report):
    summary = report.rpartition("Summary:")[2] if "Summary:" in report else ""
    values = {}
    for key, pattern in [
        ("lufs", r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS"),
        ("peak", r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS"),
        ("range", r"LRA:\s*(\d+(?:\.\d+)?)\s*LU"),
    ]:
        m = re.search(pattern, summary)
        values[key] = float(m[1]) if m else None
    return values


def meter(path: Path):
    err = ff(
        [
            *LOCAL,
            "-i",
            path.resolve(),
            "-vn",
            "-af",
            "ebur128=peak=true:framelog=verbose",
            "-f",
            "null",
            "-",
        ],
        level="info",
        timeout=900,
    )
    return parse_meter(err)


def audio_test(stats, *, needs_sound=True, minimum=-55, maximum=None):
    if not needs_sound:
        return []
    if stats.get("lufs") is None:
        return ["UNKNOWN_LOUDNESS"]
    if stats["lufs"] < minimum:
        return ["SILENCE"]
    if stats.get("peak") is None:
        return ["UNKNOWN_PEAK"]
    if maximum is not None and stats["peak"] > maximum:
        return ["PEAK"]
    return []


def verdict(issues):
    return (
        "FAIL"
        if any(not x.startswith("UNKNOWN_") for x in issues)
        else ("UNKNOWN" if issues else "PASS")
    )


def inspect_take(path, spec, *, metadata_only=False):
    info = probe(path, count=True)
    issues = []
    stats = {}
    if not info["video"] or not info["width"] or not info["height"]:
        issues.append("NO_VIDEO")
    if spec["type"] == "video":
        if info["frames"] < spec["length"]:
            issues.append("TOO_SHORT")
        if abs(info["fps"] - FPS) > 0.001:
            issues.append("FPS")
        if not info["audio"] and not spec.get("mute"):
            issues.append("NO_AUDIO")
        elif info["audio"] and not metadata_only and not spec.get("mute"):
            stats = meter(path)
            issues += audio_test(stats)
            if not info["a_seconds"]:
                issues.append("UNKNOWN_AUDIO_DURATION")
            elif info["a_seconds"] + 0.125 < spec["length"] / FPS:
                issues.append("SHORT_AUDIO")
    elif info["frames"] != 1 or info["video"] not in {"png", "mjpeg", "webp"}:
        issues.append("NOT_IMAGE")
    return {"verdict": verdict(issues), "issues": issues, "media": info, "loudness": stats}


def peak_db(path):
    """Even a 50 ms foley transient is too short for a gated loudness measurement."""
    log = ff(
        [
            *LOCAL,
            "-i",
            path,
            "-map",
            "0:a:0",
            "-af",
            "astats=measure_perchannel=none:measure_overall=Peak_level",
            "-f",
            "null",
            "-",
        ],
        level="info",
        timeout=600,
    )
    match = re.findall(r"Peak level dB:\s*(-?\d+(?:\.\d+)?|-inf)\s*$", log, re.M)
    return float(match[-1]) if match else -math.inf


def waveform(path, frames, limit=1600):
    """Decode the actual master. Emit a bounded peak envelope in timeline order."""
    samples = frames * (SAMPLE_RATE // FPS)
    n = max(SAMPLE_RATE // 12, math.ceil(samples / limit))
    audio = (
        f"aresample={SAMPLE_RATE},atrim=end_sample={samples},asetnsamples=n={n}:p=0,"
        "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,"
        "ametadata=mode=print:key=lavfi.astats.Overall.Peak_level"
    )
    log = ff(
        [*LOCAL, "-i", path, "-map", "0:a:0", "-af", audio, "-f", "null", "-"],
        level="info",
        timeout=max(300, math.ceil(frames / FPS)),
    )
    rows = re.findall(r"lavfi\.astats\.Overall\.Peak_level=(-?\d+(?:\.\d+)?|-inf)\s*$", log, re.M)
    levels = [min(100, round(100 * 10 ** (float(db) / 40))) for db in rows]
    require(0 < len(levels) <= limit, "WAVEFORM", "成片音轨不能提取可靠波形")
    return {"samples_per_bin": n, "sample_rate": SAMPLE_RATE, "peaks": levels}


def check_asset(path, kind):
    info = probe(path, count=True)
    if kind == "effect":
        require(info["audio"] and (info["seconds"] or 0) > 0, "AUDIO_FILE", f"{path.name} 缺可用音轨")
        require(peak_db(path) > -80, "BAD_AUDIO", f"{path.name} 音效无有效峰值")
    elif kind in ("room", "music", "voice"):
        require(info["audio"] and (info["seconds"] or 0) > 0, "AUDIO_FILE", f"{path.name} 缺可用音轨")
        stats = meter(path)
        require(not audio_test(stats, minimum=-58), "BAD_AUDIO", f"{path.name} 太安静或缺响度证据")
    else:
        require(
            info["frames"] == 1 and info["video"] in {"png", "mjpeg", "webp"},
            "BAD_IMAGE",
            f"{path.name} 需要单张图片",
        )
    return info


def frame(path, dest, index=None):
    """Use decoded video frames. A longer AAC tail never affects selection."""
    count = probe(path, count=True)["frames"]
    i = count - 1 if index is None else index
    require(0 <= i < count, "FRAME", f"抽帧索引 {i} 超出实际帧数 {count}")
    with staged_file(dest) as tmp:
        ff(
            [
                *LOCAL,
                "-i",
                path.resolve(),
                "-an",
                "-vf",
                f"select=eq(n\\,{i})",
                "-frames:v",
                "1",
                "-update",
                "1",
                tmp,
            ]
        )
        require(tmp.stat().st_size > 0, "FRAME", "未提取到指定帧")
    return i


def sheet(path, dest, count=None, *, replace=False):
    count = count or probe(path, count=True)["frames"]
    require(count > 0, "FRAME", "视频没有有效画面")
    indexes = sorted({round(i * (count - 1) / 5) for i in range(6)})
    select = "+".join(f"eq(n\\,{i})" for i in indexes)
    chain = (
        f"select={select},scale=384:216:force_original_aspect_ratio=decrease,"
        "pad=384:216:(ow-iw)/2:(oh-ih)/2:color=0x10171c,tile=3x2:padding=3:color=0x10171c"
    )
    with staged_file(dest, replace=replace) as tmp:
        ff(
            [
                *LOCAL,
                "-i",
                path.resolve(),
                "-an",
                "-vf",
                chain,
                "-frames:v",
                "1",
                "-update",
                "1",
                "-q:v",
                "4",
                tmp,
            ]
        )
        require(tmp.stat().st_size > 0, "SHEET", "无法生成审片图")
    return indexes


def check_master(
    path, frames, cues, shot_meters, policy=None, *, expected_measures=None, needs_sound=True
):
    limits = LIMITS | (policy or {})
    info = probe(path, count=True)
    issues = []
    stats = {}
    if info["frames"] != frames:
        issues.append("DURATION")
    if abs(info["fps"] - FPS) > 0.001:
        issues.append("FPS")
    if not info["audio"]:
        issues.append("NO_AUDIO")
    else:
        stats = meter(path)
        issues.extend(audio_test(stats, needs_sound=needs_sound, maximum=limits["max_peak_db"]))
        if info["hz"] != SAMPLE_RATE or info["channels"] != 2:
            issues.append("AUDIO_FORMAT")
        if info["a_seconds"] is None:
            issues.append("UNKNOWN_AUDIO_DURATION")
        elif abs(info["a_seconds"] - frames / FPS) > 0.050:
            issues.append("AV_END")
    previous = 0
    for cue in cues:
        if not previous <= cue["start"] < cue["end"] <= frames:
            issues.append("CUE_TIMING")
        previous = cue["end"]
    vals = [m["lufs"] for m in shot_meters if m.get("lufs") is not None]
    spread = round(max(vals) - min(vals), 3) if len(vals) >= 2 else None
    expected = max(1, len(shot_meters)) if expected_measures is None else expected_measures
    if needs_sound and len(vals) != expected:
        issues.append("UNKNOWN_SHOT_LEVELS")
    for m in shot_meters:
        issues += audio_test(m, minimum=limits["min_spoken_lufs"] if m.get("spoken") else -55)
    if spread is not None and spread > limits["max_spread_lu"]:
        issues.append("LOUDNESS_SPREAD")
    return {
        "verdict": verdict(issues),
        "issues": sorted(set(issues)),
        "media": info,
        "levels": stats,
        "spread_lu": spread,
        "shot_levels": shot_meters,
        "required_frames": frames,
        "cues": len(cues),
    }
