"""Detect shot boundaries on a common 24 fps clock and import existing footage locally."""

from __future__ import annotations

import math
import re
import tempfile
from itertools import pairwise
from pathlib import Path

from . import FPS, SAMPLE_RATE, SCHEMA
from .draft import create
from .engine import local_run
from .film import frames_to_time
from .ledger import Ledger
from .media import AAC, ENCODE, LOCAL, command, ff, probe
from .plan import Planner
from .util import digest, fingerprint, require, save


def select_boundaries(scores, total, min_frames=15, manual=None, max_frames=60 * FPS):
    require(
        6 <= min_frames <= max_frames // 2 and total >= 6,
        "SCENE_RANGE",
        "最短镜头至少 6 帧，最长为半分钟",
    )
    if manual is None:
        from bisect import bisect_left

        selected = [0, total]
        for frame, _ in sorted(scores, key=lambda r: (-r[1], r[0])):
            if frame <= 0 or frame >= total:
                continue
            pos = bisect_left(selected, frame)
            if frame - selected[pos - 1] >= min_frames and selected[pos] - frame >= min_frames:
                selected.insert(pos, frame)
    else:
        points = [0, *manual, total]
        require(
            all(type(k) is int for k in points) and all(b - a >= 6 for a, b in pairwise(points)),
            "SCENE_RANGE",
            "自选切点必须递增，所有片段至少 6 帧，省略首尾",
        )
        selected = points
    boundaries = [0]
    for a, b in pairwise(selected):
        n = math.ceil((b - a) / max_frames)
        boundaries.extend(a + round((b - a) * k / n) for k in range(1, n + 1))
    return boundaries


def display_size(info):
    """Resolve the phone's display matrix and sample aspect before choosing an edit canvas."""
    w, h = info["width"], info["height"]
    try:
        num, den = map(int, info.get("sar", "1:1").split(":"))
        ratio = num / den if num > 0 and den > 0 else 1
    except (ValueError, AttributeError):
        ratio = 1
    w, h = max(2, 2 * round(w * max(1, ratio) / 2)), max(2, 2 * round(h * max(1, 1 / ratio) / 2))
    require(
        w * h <= 64000000 and max(w, h) <= 16384,
        "SOURCE_SIZE",
        "校正像素后画面过大，请先转为常规方形像素素材",
    )
    if round(info.get("rotation", 0) / 90) % 2:
        return h, w
    return w, h


def audio_clock(offset):
    return f"asetpts=PTS-STARTPTS+({offset:.9f})/TB,aresample={SAMPLE_RATE}:async=1:first_pts=0"


def analyze(path, *, threshold=15, min_frames=15, manual=None):
    path = Path(path).resolve()
    require(
        0.1 <= threshold <= 100 and math.isfinite(threshold), "THRESHOLD", "场景阈值范围为 0.1 至 100"
    )
    require(
        path.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"),
        "FILE",
        "只读取已有的本地视频文件",
    )
    info = probe(path)
    require(info["video"] and info["width"] and info["height"], "VIDEO", "需要可解码的画面")
    require(not info.get("simulation"), "SIM_SOURCE", "请勿将模拟预演当作原始影片导入")
    duration = info.get("v_seconds") or info["seconds"] or 0
    require(0.2 <= duration <= 7201, "DURATION", "当前单次解析支持最长两小时视频")
    w, h = display_size(info)
    offset = (
        round(info["audio_start"] - info["video_start"], 9)
        if info["audio_start"] is not None and info["video_start"] is not None
        else 0
    )
    require(abs(offset) <= 7200, "AUDIO_OFFSET", "原片两路音画起点相差超过两小时")
    sha = digest(path)
    args = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-nostats",
        "-progress",
        "pipe:1",
        "-filter_threads",
        "2",
        *LOCAL,
        "-i",
        path,
        "-map",
        "0:v:0",
        "-vf",
        f"setpts=PTS-STARTPTS,fps={FPS},scale=320:180,scdet=threshold={threshold}",
    ]
    if info["audio"]:
        args += [
            "-map",
            "0:a:0",
            "-af",
            audio_clock(offset)
            + f",apad=whole_dur={duration + 1:.9f},atrim=duration={duration + 1:.9f},silencedetect=noise=-60dB:d=0.20",
        ]
    output, log = command([*args, "-f", "null", "-"], timeout=max(180, int(duration * 3)))
    frames = re.findall(r"(?m)^frame=\s*(\d+)", output)
    require(frames and "progress=end" in output, "SCAN", "无法核对视频帧数")
    total = int(frames[-1])
    require(6 <= total <= 7200 * FPS, "DURATION", "帧数超出可编辑范围")
    scores = [
        (round(float(t) * FPS), float(score))
        for score, t in re.findall(
            r"lavfi\.scd\.score:\s*([\d.eE+-]+),\s*lavfi\.scd\.time:\s*([\d.eE+-]+)", log
        )
    ]
    silent = []
    start = None
    for kind, t in re.findall(r"silence_(start|end):\s*([\d.eE+-]+)", log):
        if kind == "start":
            start = max(0, round(float(t) * FPS))
        elif start is not None:
            end = min(total, round(float(t) * FPS))
            if start < end:
                silent.append([start, end])
            start = None
    if start is not None and start < total:
        silent.append([start, total])
    if not info["audio"]:
        silent = [[0, total]]
    cuts = select_boundaries(scores, total, min_frames=min_frames, manual=manual)
    require(len(cuts) - 1 <= 2400, "COUNT", "切分过细，请增加最短持续帧数或提高检测阈值")
    segments = []
    for n, (a, b) in enumerate(pairwise(cuts), 1):
        quiet = not info["audio"] or any(i <= a + 1 and j >= b - 1 for i, j in silent)
        segments.append(
            {
                "id": f"S{n:04}",
                "start": a,
                "end": b,
                "frames": b - a,
                "timecode": frames_to_time(a),
                "audio": "mute" if quiet else "ambience",
            }
        )
    require(digest(path) == sha, "CHANGED", "扫描期间原文件已被替换")
    analysis = {
        "sha256": sha,
        "fps": FPS,
        "input_fps": round(info["fps"], 6),
        "input_audio": bool(info["audio"]),
        "frames": total,
        "seconds": total / FPS,
        "width": w,
        "height": h,
        "rotation": info["rotation"],
        "input_sar": info["sar"],
        "audio_offset": offset,
        "cuts": cuts[1:-1],
        "silence": silent,
        "segments": segments,
        "source": "automatic" if manual is None else "manual",
    }
    return {**analysis, "approval": fingerprint(analysis)}


def source_story(scan, rights, title):
    require(rights and rights.strip(), "RIGHTS", "需要记录本次已有影片的使用授权")
    w, h = scan["width"], scan["height"]
    aspect = "landscape" if w > h * 1.10 else "portrait" if h > w * 1.10 else "square"
    doc = {
        "schema": SCHEMA,
        "id": "source_" + scan["sha256"][:12],
        "title": title or "素材重剪",
        "aspect": aspect,
        "style": "Preserve shot boundaries from the supplied footage.",
        "assets": {},
        "chapters": [],
        "origin": {
            "sha256": scan["sha256"],
            "frames": scan["frames"],
            "rights": rights,
            "analysis": scan["approval"],
        },
    }
    for i, item in enumerate(scan["segments"]):
        if i % 24 == 0:
            n = len(doc["chapters"]) + 1
            doc["chapters"].append({"id": f"C{n:03}", "title": f"素材段 {n}", "shots": []})
        doc["chapters"][-1]["shots"].append(
            {
                "id": item["id"],
                "source_in": item["start"],
                "source_frames": item["frames"],
                "frames": item["frames"],
                "mode": "text",
                "quality": "draft",
                "beat": "原片 " + item["timecode"],
                "visual": "Original footage at " + item["timecode"],
                "speech": {"mode": item["audio"]},
            }
        )
    return doc


def _normalize(path, scan, destination):
    """Decode once on a common frame clock. PCM intermediates avoid AAC priming at each cut."""
    from shutil import disk_usage

    pixels = scan["width"] * scan["height"]
    reserve = max(
        32 * 1024**2,
        int(
            (scan["frames"] * pixels * 0.025)
            + (scan["seconds"] * SAMPLE_RATE * 4 if scan["input_audio"] else 0)
        ),
    )
    require(
        disk_usage(destination.parent).free > reserve,
        "DISK",
        "工作盘剩余空间较少，请分段导入",
        estimated_bytes=reserve,
    )
    args = [
        *LOCAL,
        "-i",
        path,
        "-map",
        "0:v:0",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-vf",
        f"setpts=PTS-STARTPTS,fps={FPS},scale={scan['width']}:{scan['height']},setsar=1,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "3",
        "-crf",
        "12",
        "-g",
        "24",
    ]
    if scan["input_audio"]:
        args += [
            "-map",
            "0:a:0",
            "-af",
            audio_clock(scan["audio_offset"])
            + f",apad,atrim=end_sample={scan['frames'] * (SAMPLE_RATE // FPS)}",
            "-c:a",
            "pcm_s16le",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
        ]
    ff([*args, destination], timeout=max(240, int(scan["seconds"] * 6)))
    info = probe(destination, count=True)
    require(
        info["frames"] == scan["frames"]
        and info["width"] == scan["width"]
        and info["height"] == scan["height"]
        and not info.get("rotation"),
        "SCAN",
        "素材分析与标准化帧数或显示尺寸不一致",
    )


def _extract(path, segment, out, has_audio):
    whole = segment["start"] // FPS
    first = segment["start"] % FPS
    last = first + segment["frames"]
    v = f"trim=start_frame={first}:end_frame={last},setpts=PTS-STARTPTS"
    args = ["-ss", str(whole), *LOCAL, "-i", path, "-map", "0:v:0", "-vf", v, *ENCODE]
    if has_audio:
        rate = SAMPLE_RATE // FPS
        args += [
            "-map",
            "0:a:0",
            "-af",
            f"atrim=start_sample={first * rate}:end_sample={last * rate},asetpts=N/SR/TB",
            *AAC,
        ]
    ff([*args, out])
    require(
        probe(out, count=True)["frames"] == segment["frames"],
        "FRAMES",
        "视频入出点与计划不符",
        unit=segment["id"],
    )


def import_video(
    root,
    source,
    *,
    rights,
    title=None,
    approval=None,
    threshold=15,
    min_frames=15,
    manual=None,
    progress=None,
):
    """Publish a complete independent project. The source and any existing project stay untouched."""
    import os

    require(not root.exists(), "EXISTS", "素材导入要求全新的项目路径")
    source = source.resolve()
    scan = analyze(source, threshold=threshold, min_frames=min_frames, manual=manual)
    if approval is not None:
        require(scan["approval"] == approval, "APPROVAL", "切点或素材已发生变化")
    data = source_story(scan, rights, title)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=root.parent) as d:
        work = Path(d)
        project = work / "film"
        film = create(project, data)
        ref = work / "normalized.mkv"
        _normalize(source, scan, ref)
        paths = {}
        for i, e in enumerate(scan["segments"], 1):
            if progress:
                progress(i, len(scan["segments"]), "切分 " + e["id"])
            dest = work / (e["id"] + ".mp4")
            _extract(ref, e, dest, scan["input_audio"])
            paths[e["id"]] = dest
        require(digest(source) == scan["sha256"], "CHANGED", "导入期间原片发生变化，未发布项目")
        with Ledger(film) as db:
            result = local_run(db, Planner(db, "local").plan(), files=paths, progress=progress)
            require(
                len(result["rendered"]) == len(paths) and all(r["selected"] for r in result["rendered"]),
                "COUNT",
                "镜头导入不完整",
            )
            save(project / "source-map.json", scan)
            with db.db:
                db.event(
                    "video_import",
                    {
                        "input_sha": scan["sha256"],
                        "rights": rights,
                        "frames": scan["frames"],
                        "scan": scan["approval"],
                        "shots": len(paths),
                    },
                )
        require(not root.exists(), "EXISTS", "目标工程已存在")
        os.rename(project, root)
    return {
        **film.summary(),
        "project": str(root),
        "backend": "local",
        "source_sha256": scan["sha256"],
        "cuts": scan["cuts"],
        "muted": [s["id"] for s in scan["segments"] if s["audio"] == "mute"],
        "source_map": str(root / "source-map.json"),
        "gpu_seconds": 0,
    }
