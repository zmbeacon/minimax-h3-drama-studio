"""Portable post-production package with a locked picture and editable audio/captions."""

from __future__ import annotations

import hashlib
import re
import tempfile
import zipfile
from itertools import pairwise
from pathlib import Path

from . import FPS
from .edit import verify_cut
from .media import LOCAL, PROXY_TAG, ff, probe
from .util import clean_id, digest, inside, put_text, read_json, require, save, staged_file


def _picture_and_mix(src, picture, mix, frames, sim):
    # Remux both streams without re-encoding. Never bring the original footage, notes or metadata.
    drop = ["-map_metadata", "-1", "-map_chapters", "-1"]
    tags = PROXY_TAG if sim else []
    ff(
        [
            *LOCAL,
            "-i",
            src,
            "-map",
            "0:v:0",
            "-an",
            "-c:v",
            "copy",
            *drop,
            *tags,
            picture,
            "-map",
            "0:a:0",
            "-vn",
            "-c:a",
            "copy",
            *drop,
            *tags,
            mix,
        ],
        timeout=1200,
    )
    video = probe(picture, count=True)
    audio = probe(mix, count=True)
    require(
        video["frames"] == frames
        and not video["audio"]
        and video["simulation"] == sim
        and audio["audio"] == "aac"
        and not audio["video"]
        and abs((audio["a_seconds"] or 0) - frames / FPS) < 0.05,
        "HANDOFF",
        "画面与参考混音拆封失败",
    )


def _spans(edl):
    items = edl["clips"]
    boundaries = [e["start"] for e in items] + [edl["frames"]]
    for shot, (a, b) in zip(items, pairwise(boundaries), strict=True):
        require(0 <= a < b <= edl["frames"], "HANDOFF", "镜号时间顺序不正确")
        yield clean_id(shot["shot"]), a, b


def _timeline(edl, dest, simulation, otio):

    def span(a, b):
        return otio.opentime.TimeRange(
            otio.opentime.RationalTime(a, FPS), otio.opentime.RationalTime(b - a, FPS)
        )

    full = span(0, edl["frames"])
    timeline = otio.schema.Timeline(name="H3 rehearsal" if simulation else "H3 review")
    picture = otio.schema.Track(name="Picture", kind=otio.schema.TrackKind.Video)
    for name, a, b in _spans(edl):
        media = otio.schema.ExternalReference(target_url="picture.mp4", available_range=full)
        picture.append(otio.schema.Clip(name=name, media_reference=media, source_range=span(a, b)))
    timeline.tracks.append(picture)
    for name, leaf in sorted(edl["stems"].items()):
        track = otio.schema.Track(name=name, kind=otio.schema.TrackKind.Audio)
        media = otio.schema.ExternalReference(target_url=leaf, available_range=full)
        track.append(otio.schema.Clip(name=name, media_reference=media, source_range=full))
        timeline.tracks.append(track)
    for cue in edl["captions"]:
        timeline.tracks.markers.append(
            otio.schema.Marker(
                name=cue["text"],
                marked_range=span(cue["start"], cue["end"]),
                color=otio.schema.MarkerColor.YELLOW,
            )
        )
    timeline.metadata["h3"] = {
        "simulation": simulation,
        "fps": FPS,
        "transitions": "baked",
        "language": edl["subtitle_lang"],
    }
    require(timeline.duration().value == edl["frames"], "OTIO_TIME", "后期时间轴时长不正确")
    otio.adapters.write_to_file(timeline, str(dest))
    check = otio.adapters.read_from_file(str(dest))
    require(
        check.duration().value == edl["frames"] and len(check.tracks) == len(edl["stems"]) + 1,
        "OTIO_TIME",
        "后期时间轴回读失败",
    )


def handoff(db, key, destination, *, otio=False):
    """Package exactly one verified export. Keep portable cues but strip private directions."""
    require(
        destination.suffix.lower() == ".zip" and not destination.resolve().is_relative_to(db.root),
        "HANDOFF",
        "后期交换包需要工程目录外的新 ZIP 路径",
    )
    record, source = verify_cut(db, key)
    edl = read_json(source / "timeline.json")
    require(
        not edl.get("burned") and edl.get("stems"),
        "NEED_CLEAN",
        "需要无压字、含分轨的剪辑，请用 edit --sidecar-only --stems 另存",
    )
    require(record["technical"] == "PASS", "HOLD", "请先处理技术检查中的缺项")
    keep = {}
    for name, leaf in edl["stems"].items():
        require(
            name in ("original", "dialogue", "room", "music", "effects")
            and leaf == "stem-" + name + ".flac"
            and leaf in record["files"],
            "HANDOFF",
            "分轨清单无效",
        )
        keep[leaf] = record["files"][leaf]
    for name, sha in record["files"].items():
        if re.fullmatch(r"captions(?:\.[a-zA-Z0-9-]+)?\.(?:srt|vtt)", name):
            keep[name] = sha
    if otio:
        from .timeline import require_otio

        module = require_otio()
    with staged_file(destination) as stage, tempfile.TemporaryDirectory(dir=stage.parent) as tmp:
        work = Path(tmp)
        _picture_and_mix(
            source / "film.mp4",
            work / "picture.mp4",
            work / "reference.m4a",
            edl["frames"],
            record["simulation"],
        )
        require(
            digest(source / "film.mp4") == record["files"]["film.mp4"], "CHANGED", "分离时成片发生变化"
        )
        rows = ["shot,record_in,record_out_exclusive,fps"]
        rows.extend(f"{name},{a},{b},{FPS}" for name, a, b in _spans(edl))
        put_text(work / "cuts.csv", "\n".join(rows) + "\n")
        if otio:
            _timeline(edl, work / "timeline.otio", record["simulation"], module)
        files = {**keep, **{p.name: digest(p) for p in work.iterdir()}}
        info = {
            "format": "h3-handoff-1",
            "cut": record["id"],
            "state": record["state"],
            "simulation": record["simulation"],
            "frames": edl["frames"],
            "fps": FPS,
            "size": edl["size"],
            "subtitle_lang": edl["subtitle_lang"],
            "stems": edl["stems"],
            "files": files,
            "notes": [
                "画面已包含所有转场和表演动作。镜号表记录每镜在成片中的首次出现，终点不包含在内。",
                "分轨从零对齐，取自主限幅器之前。reference.m4a 仅用于对照，请勿和分轨一起播放。",
                "本包包含所有已导出的字幕语言和可独听的声音分轨。交接前请检查授权。",
            ],
        }
        save(work / "handoff.json", info)
        expected = {**files, "handoff.json": digest(work / "handoff.json")}
        with zipfile.ZipFile(stage, "w", allowZip64=True) as z:
            for leaf in expected:
                z.write(inside(source if leaf in keep else work, leaf), leaf)
        with zipfile.ZipFile(stage) as z:
            for leaf, sha in expected.items():
                with z.open(leaf) as src:
                    require(
                        hashlib.file_digest(src, "sha256").hexdigest() == sha,
                        "CHANGED",
                        "后期包校验失败",
                    )
    return {
        "file": str(destination),
        "sha256": digest(destination),
        "files": sorted(expected),
        "cut": key,
        "includes_raw": False,
        "sent": False,
        "simulation": record["simulation"],
        "state": record["state"],
    }
