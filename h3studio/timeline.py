"""Frame-exact edit decisions. Only the renderer turns these into media."""

from __future__ import annotations

from fractions import Fraction
from html import escape
from urllib.parse import quote

from . import FPS
from .film import Film, frames_to_time, raw_frames, source_end
from .speech import local_cue
from .util import StudioError, inside, require


def layout(film: Film, takes: dict, chapter=None):
    entries = []
    cursor = 0
    for ch in film.data["chapters"]:
        if chapter is not None and ch["id"] != chapter:
            continue
        for shot in ch["shots"]:
            key = shot["id"]
            row = takes[key]
            length = shot["frames"]
            speed = Fraction(str(shot.get("speed", 1)))
            trim = shot.get("trim", 0)
            ov = shot.get("overlap", 0)
            e = {
                "shot": key,
                "chapter": ch["id"],
                "take": row["id"],
                "path": row["path"],
                "sha256": row["checksum"],
                "in": trim,
                "out_exclusive": source_end(shot),
                "raw_frames": (row.get("report") or {}).get("media", {}).get("frames", raw_frames(shot)),
                "speed": float(speed),
                "start": cursor,
                "end": cursor + length,
                "frames": length,
                "transition": shot.get("transition", "cut"),
                "overlap": ov,
                "fade_out": shot.get("fade_out", 0),
            }
            speech = shot["speech"]
            if "source_in" in shot:
                e["origin"] = {
                    "sha256": film.data["origin"]["sha256"],
                    "in": shot["source_in"] + trim,
                    "out_exclusive": shot["source_in"] + source_end(shot),
                }
            if shot["mode"] == "layers" or (
                speech["mode"] == "voiceover"
                and not (row.get("report") or {}).get("media", {}).get("audio")
            ):
                e["raw_silent"] = True
            a, b, provenance = local_cue(film, shot, row)
            start = cursor + a - speech.get("lead", 0)
            require(0 <= start < cursor + b, "CUE_RANGE", f"{key} 的声音或字幕超出可编辑范围")
            if speech["mode"] == "voiceover" and start < cursor and entries:
                require(start >= entries[-1]["start"], "LEAD", "旁白提前量超过上一镜")
            e["line"] = {
                "mode": speech["mode"],
                "start": start,
                "end": cursor + b,
                "text": shot.get("caption", speech.get("text", "")),
                "timing": provenance,
            }
            entries.append(e)
            cursor += length - ov
    require(entries, "EMPTY", "时间轴缺少有效镜头")
    return {
        "fps": FPS,
        "frames": cursor,
        "chapter": chapter,
        "revision": film.revision,
        "project": film.id,
        "clips": entries,
    }


def cues(edl):
    result = []
    last = 0
    for rec in edl["clips"]:
        c = rec["line"]
        if not c["text"]:
            continue
        require(
            last <= c["start"] < c["end"] <= edl["frames"],
            "CUE_OVERLAP",
            f"{rec['shot']} 的字幕重叠或超出剪辑边界，请调整时间",
        )
        result.append({"shot": rec["shot"], **c})
        last = c["end"]
    return result


def srt(items):
    out = []
    for i, c in enumerate(items, 1):
        # Keep authored words, remove subtitle block separators.
        text = "\n".join(t for line in c["text"].splitlines() if (t := line.strip()))
        out.append(f"{i}\n{frames_to_time(c['start'])} --> {frames_to_time(c['end'])}\n{text}\n")
    return "\n".join(out)


def vtt(items):
    def stamp(frame):
        return frames_to_time(frame).replace(",", ".")

    lines = ["WEBVTT\n"]
    for c in items:
        text = escape(c["text"], quote=False)
        lines.append(f"{stamp(c['start'])} --> {stamp(c['end'])}\n{text}\n")
    return "\n".join(lines)


def require_otio():
    try:
        import opentimelineio as otio
    except ImportError as e:
        raise StudioError("OTIO", "可选导出需要 opentimelineio") from e
    return otio


def write_otio(edl, path, project_root):
    """Reference cut plus speed, dissolves, shot metadata and timing, no embedded media."""
    otio = require_otio()

    def rt(n):
        return otio.opentime.RationalTime(n, FPS)

    def span(t, n):
        return otio.opentime.TimeRange(rt(t), rt(n))

    timeline = otio.schema.Timeline(name=edl["project"])
    tracks = [otio.schema.Track(name="A"), otio.schema.Track(name="B")]
    previous_ends = [0, 0]
    for idx, item in enumerate(edl["clips"]):
        # Alternating tracks preserve both complete sides of a dissolve with no invented handles.
        t = idx % 2
        pad = item["start"] - previous_ends[t]
        if pad:
            tracks[t].append(otio.schema.Gap(source_range=span(0, pad)))
        # Published cuts and deliveries both sit two levels under the project root.
        # The temporary edit folder is one level deeper and must never leak into the interchange.
        media_file = inside(project_root, item["path"])
        require(media_file.is_file(), "OTIO_SOURCE", "用于交换的原片缺失")
        media = otio.schema.ExternalReference(
            target_url="../../" + quote(item["path"], safe="/_-."),
            available_range=span(0, item["raw_frames"]),
        )
        clip = otio.schema.Clip(
            name=item["shot"], media_reference=media, source_range=span(item["in"], item["frames"])
        )
        if item["speed"] != 1:
            clip.effects.append(otio.schema.LinearTimeWarp(time_scalar=item["speed"]))
        clip.metadata["h3"] = item
        tracks[t].append(clip)
        previous_ends[t] = item["end"]
    timeline.tracks.extend(t for t in tracks if len(t))
    timeline.metadata["h3"] = {"revision": edl["revision"], "fps": FPS, "frames": edl["frames"]}
    require(timeline.duration().value == edl["frames"], "OTIO_TIME", "OTIO 时长不匹配")
    otio.adapters.write_to_file(timeline, str(path))
