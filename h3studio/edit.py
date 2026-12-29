"""Frame-indexed, CPU-only editing with bounded fan-in and explicit voice windows."""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from fractions import Fraction
from pathlib import Path

from . import FPS, __version__
from .captions import burn_copy, burn_filter, check_language, write_tracks
from .conform import DEFAULT_MIB, Conform
from .diagnostics import scan_native, scan_picture
from .effects import effect_bus
from .engine import media_for_cut
from .film import SPOKEN, Film
from .media import (
    AAC,
    ENCODE,
    LOCAL,
    PROXY_TAG,
    audio_test,
    available_font,
    capabilities,
    check_asset,
    check_master,
    ff,
    meter,
    probe,
    sheet,
    verdict,
    waveform,
)
from .speech import SAMPLES, alignment_path, prepare_voice, source_voice, voice_bus
from .timeline import layout, write_otio
from .util import StudioError, digest, fingerprint, inside, now, read_json, require, save, uid

INTERMEDIATE = [
    "-c:v",
    "libx264",
    "-preset",
    "veryfast",
    "-crf",
    "12",
    "-pix_fmt",
    "yuv420p",
    "-threads",
    "3",
    "-c:a",
    "pcm_s16le",
    "-ac",
    "2",
    "-ar",
    "48000",
]
REVIEW = ("story", "continuity", "performance", "speech", "sound", "captions", "ending", "rights")


def _speech(film, edl, temp, sim, voices, post_inputs):
    parts = []
    missing = []
    cast = sorted(k for k, a in film.assets.items() if a["kind"] == "actor")
    for e in edl["clips"]:
        line = e["line"]
        if line["mode"] not in SPOKEN:
            continue
        key = e["shot"]
        shot = film.shots[key]
        speech = shot["speech"]
        if line["mode"] == "native" and not sim:
            if line["timing"] == "estimate":
                missing.append(f"UNKNOWN_TIMING_{key}")
            continue
        if (
            sim
            and voices == "guide"
            and (line["mode"] == "native" or speech.get("source", "recording") != "recording")
        ):
            missing.append(f"UNKNOWN_REHEARSAL_VOICE_{key}")
            line["timing"] = "guide-only"
            continue
        proxy = sim and (line["mode"] == "native" or speech.get("source", "recording") != "recording")
        src = source_voice(film, shot, proxy=proxy)
        sha = digest(src)
        post_inputs[src.relative_to(film.root).as_posix()] = sha
        path = temp / f"voice_{key}.wav"
        pitch = 1.0
        if proxy and len(cast) > 1 and speech.get("actor") in cast and not speech.get("voice_name"):
            # Differentiated scratch voices for a rehearsal, never applied to actual recordings.
            colours = (1.015, 0.85, 0.94, 1.07, 0.9)
            pitch = colours[cast.index(speech["actor"]) % len(colours)]
            line["proxy_pitch_ratio"] = pitch
        n, stats = prepare_voice(
            src, path, line["end"] - line["start"], speech.get("gain_db", 0), pitch=pitch
        )
        line.update(
            end=line["start"] + n, timing="proxy" if proxy else "voice", sha256=sha, levels=stats
        )
        parts.append((line["start"], path))
        if "response" in shot:
            from .performance import prepare_response

            prepare_response(film, shot, e, path, post_inputs)
    bus = None
    if parts:
        bus = temp / "dialogue.wav"
        voice_bus(parts, edl["frames"], bus)
    return bus, missing


def _frame_clock(speed, frames):
    """Assign source frame i the first output tick >= i / speed, exactly as in source_index()."""
    ratio = Fraction(str(speed))
    if FPS * ratio.numerator > 2**31 - 1:
        # AVRational is 32-bit. Choose a representable slope with identical integer samples
        # over this finite shot, including rates infinitesimally below a frame boundary.
        ratio = max(Fraction(int(n * ratio), n) for n in range(1, frames + 1))
    return f"settb=1/{FPS * ratio.numerator},setpts=N*{ratio.denominator},fps={FPS}:round=up"


def _segment(path, e, size, work, sim, limits, film=None):
    w, h = size
    dur = e["frames"] / FPS
    n = e["frames"] * SAMPLES
    offset = e["in"] / FPS
    speed = e["speed"]
    clip = work / ("v_" + e["shot"] + ".mkv")
    mode = "mute" if e.get("raw_silent") else e["line"]["mode"]
    is_spoken = mode == "native" and not sim
    video = (
        f"trim=start_frame={e['in']}:end_frame={e['out_exclusive']},"
        f"{_frame_clock(speed, e['frames'])},"
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
        f"tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={e['frames']},format=yuv420p"
    )
    plates = []
    if e.get("response", {}).get("states"):
        from .performance import performance_graph

        plates, video = performance_graph(film, e, size, video)
    else:
        video = "[0:v:0]" + video
    if e["fade_out"]:
        video += f",fade=t=out:s={e['frames'] - e['fade_out']}:n={max(1, e['fade_out'] - 1)}"
    target = -32 if sim else (-18 if is_spoken else -22)
    texture = ""
    if sim:
        # Shape the broad-band timing stimulus into a quiet, slowly changing noise floor.
        texture = "highpass=f=65,lowpass=f=1400,tremolo=f=0.27:d=0.38,"
    fade = min(0.035, dur / 6)
    end_fade = max(fade, e["fade_out"] / FPS)
    if mode == "mute":
        sound = "anullsrc=r=48000:cl=stereo"
    elif "origin" in e:
        # Archive shots share a continuous soundtrack. Preserve its dynamics and edit points.
        # A loudness normalizer, edge fades or atempo=1 on every micro-cut would change it.
        sound = (
            f"[0:a:0]aresample=48000,atrim=start_sample={e['in'] * SAMPLES}:"
            f"end_sample={e['out_exclusive'] * SAMPLES},asetpts=N/SR/TB"
        )
        if speed != 1:
            sound += f",atempo={speed:.8f}"
        if e["fade_out"]:
            sound += f",afade=t=out:st={dur - end_fade:.6f}:d={end_fade:.6f}"
    else:
        sound = (
            f"[0:a:0]atrim=start={offset:.9f}:end={offset + dur * speed:.9f},asetpts=PTS-STARTPTS,"
            f"atempo={speed:.8f},{texture}loudnorm=I={target}:LRA=9:TP=-2.5,aresample=48000,"
            f"aformat=channel_layouts=stereo,afade=t=in:d={fade:.6f},"
            f"afade=t=out:st={dur - end_fade:.6f}:d={end_fade:.6f}"
        )
    sound += f",apad=whole_len={n},atrim=end_sample={n},asetpts=N/SR/TB"
    from .layers import _render

    _render(
        [*LOCAL, "-i", path, *plates],
        f"{video}[vv];{sound}[aa]",
        [
            "-map",
            "[vv]",
            "-map",
            "[aa]",
            *INTERMEDIATE,
            clip,
        ],
        timeout=max(300, int(dur * 12)),
    )
    stats = None
    if mode != "mute" and "origin" not in e:
        stats = meter(clip) | {"spoken": is_spoken, "shot": e["shot"]}
        require(
            not audio_test(stats, minimum=limits["min_spoken_lufs"] if is_spoken else -55),
            "SHOT_AUDIO",
            f"{e['shot']} 的有效剪辑区间无可用音频",
        )
    return (clip, e["frames"], e["transition"], e["overlap"]), stats


def _merge(group, output):
    inputs = []
    filters = []
    for i, (file, frames, *_) in enumerate(group):
        inputs.extend([*LOCAL, "-i", file])
        filters.extend(
            [
                f"[{i}:v]fps={FPS},settb=1/{FPS},setpts=N[v{i}]",
                f"[{i}:a]aresample=48000,atrim=end_sample={frames * SAMPLES},asetpts=N/SR/TB[a{i}]",
            ]
        )
    length = group[0][1]
    v, a = "[v0]", "[a0]"
    for i in range(1, len(group)):
        _, _, mode, overlap = group[i - 1]
        vout, aout = f"[mixv{i}]", f"[mixa{i}]"
        if overlap:
            fade = "fadeblack" if mode == "black" else "fade"
            vf = f"xfade=transition={fade}:duration={overlap / FPS:.9f}:offset={(length - overlap) / FPS:.9f}"
            af = f"acrossfade=ns={overlap * SAMPLES}:c1=tri:c2=tri"
        else:
            vf = "concat=n=2:v=1:a=0"
            af = "concat=n=2:v=0:a=1"
        filters.extend(
            [f"{v}[v{i}]{vf},settb=1/{FPS},setpts=N{vout}", f"{a}[a{i}]{af},asetpts=N/SR/TB{aout}"]
        )
        v, a = vout, aout
        length += group[i][1] - overlap
    ff(
        [*inputs, "-filter_complex", ";".join(filters), "-map", v, "-map", a, *INTERMEDIATE, output],
        timeout=max(300, length // FPS * 4),
    )
    return output, length, group[-1][2], group[-1][3]


def _master(merged, voices, tracks, edl, out, burn, font, work, effects=None, stems=False):
    """Mix a continuous bed once across chapter/shot boundaries. Duck only around speech."""
    length = edl["frames"]
    samples = length * SAMPLES
    secs = length / FPS
    args = [*LOCAL, "-i", merged]
    mix = ["[original]"]
    names = ["original"]
    filters = ["[0:a]aresample=48000,asetpts=N/SR/TB[original]"]
    idx = 1
    for label, source in (("dialogue", voices), ("effects", effects)):
        if source:
            args.extend([*LOCAL, "-i", source])
            mix.append(f"[{idx}:a]")
            names.append(label)
            idx += 1
    for typ, track in tracks.items():
        args.extend(["-stream_loop", "-1", *LOCAL, "-i", track["file"]])
        start = track.get("offset", 0) * SAMPLES
        gain = track.get("gain_db", 0)
        target = -31 if typ == "room" else -25
        fade = min(0.8, secs * 0.2)
        stream = (
            f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=start_sample={start}:end_sample={start + samples},asetpts=N/SR/TB,"
            f"loudnorm=I={target}:LRA=10:TP=-3,aresample=48000,volume={gain}dB,"
            f"afade=t=in:d={fade:.6f},afade=t=out:st={secs - fade:.6f}:d={fade:.6f}"
        )
        if typ == "music":
            # Sample-accurate dialogue key track, independent of the rain and impact effects.
            windows = [
                (c["line"]["start"], c["line"]["end"])
                for c in edl["clips"]
                if c["line"]["mode"] in SPOKEN
            ]
            if windows:
                import wave

                keyfile = work / "duck.wav"
                with wave.open(str(keyfile), "wb") as keywave:
                    keywave.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                    cursor = 0
                    for a, b in windows:
                        head = max(cursor, round(a * 8000 / FPS) - 600)
                        end = min(round(secs * 8000), round(b * 8000 / FPS) + 320)
                        keywave.writeframesraw(b"\x00\x00" * (head - cursor))
                        keywave.writeframesraw(b"\x30\x5c" * max(0, end - head))
                        cursor = max(end, head)
                    keywave.writeframesraw(b"\x00\x00" * (round(secs * 8000) - cursor))
                args.extend([*LOCAL, "-i", keyfile])
                idx += 1
                stream += f"[music_raw];[music_raw][{idx}:a]sidechaincompress=threshold=0.18:ratio=3:attack=35:release=400"
        filters.append(stream + f"[{typ}]")
        mix.append(f"[{typ}]")
        names.append(typ)
        idx += 1
    extra = []
    edl["stems"] = {}
    if stems:
        for i, (name, audio) in enumerate(zip(names, mix, strict=True)):
            filters.append(
                f"{audio}aresample=48000,aformat=channel_layouts=stereo,"
                f"apad=whole_len={samples},atrim=end_sample={samples},asplit=2[bus{i}][tap{i}]"
            )
            mix[i] = f"[bus{i}]"
            leaf = f"stem-{name}.flac"
            extra.extend(
                [
                    "-map",
                    f"[tap{i}]",
                    "-c:a",
                    "flac",
                    "-frame_size",
                    "4608",
                    "-sample_fmt",
                    "s32",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    out.resolve().parent / leaf,
                ]
            )
            edl["stems"][name] = leaf
    filters.append(
        "".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0,"
        f"alimiter=limit=0.79:level=0:latency=1,aresample=48000,apad=whole_len={samples},atrim=end_sample={samples}[final]"
    )
    if burn:
        args += ["-vf", burn_filter(edl["text_style"], font)]
    ff(
        [
            *args,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "0:v:0",
            "-map",
            "[final]",
            *ENCODE,
            *AAC,
            *(PROXY_TAG if edl["backend"] in ("sim", "loop") else []),
            "-movflags",
            "+faststart",
            out.resolve(),
            *extra,
        ],
        cwd=work,
        timeout=max(600, math.ceil(secs * 5)),
    )


def _soundtracks(film):
    tracks = {}
    for kind, settings in film.tracks.items():
        k = settings["asset"]
        path = film.media(k)
        info = check_asset(path, kind)
        require(
            settings.get("offset", 0) / FPS < info["seconds"], "TRACK_OFFSET", f"{k} 入点超过素材长度"
        )
        tracks[kind] = {**settings, "file": path, "sha256": digest(path)}
    return tracks


def _reuse(db, backend, chapter, signature):
    """Only reuse the latest matching, technically passed cut. Never promote a HOLD."""
    f = db.film
    for row in db.rows(
        "SELECT id FROM exports WHERE backend=? AND revision=? ORDER BY rowid DESC",
        (backend, f.revision),
    ):
        r = db.export(row["id"])
        if r["chapter"] != chapter:
            continue
        if (
            r.get("edit_key") != signature
            or r["technical"] != "PASS"
            or r["state"] not in ("REVIEW", "SIMULATION")
        ):
            return None
        try:
            if not db.post_current(r):
                return None
            _, folder = verify_cut(db, r["id"])
            report = read_json(folder / "qc.json")
            if report["verdict"] != "PASS":
                return None
        except (StudioError, OSError, KeyError):
            return None
        require(Film.load(f.root).revision == f.revision, "PLAN_CHANGED", "复核期间剧本改变")
        counters = {
            **r.get("cache", {}),
            "reused_shots": len(r["takes"]),
            "rendered_shots": 0,
            "merged_groups": 0,
            "damaged": 0,
            "hits": 0,
            "new_bytes": 0,
            "skipped_writes": 0,
        }
        return {
            **r,
            "ok": True,
            "video": str(folder / "film.mp4"),
            "qc": report,
            "cache": counters,
            "reused_export": True,
        }
    return None


def edit(
    db,
    backend,
    *,
    chapter=None,
    voices="guide",
    burn=True,
    otio=False,
    progress=None,
    cache_mib=DEFAULT_MIB,
    reuse=False,
    stems=False,
    subtitle_lang="original",
):
    f = db.film
    check_language(f, subtitle_lang)
    if "origin" in f.data:
        from .project import verify_origin

        verify_origin(f)
    sim = backend in ("sim", "loop")
    require(voices in ("guide", "system"), "VOICE", "模拟人声参数不正确")
    keys = f.scope(chapter)
    spoken = any(f.shots[k]["speech"]["mode"] in SPOKEN for k in keys)
    caps = capabilities(
        burn=burn and (spoken or any(f.shots[k].get("caption") for k in keys)),
        duck=spoken and "music" in f.tracks,
        rehearsal=sim,
        stems=stems,
    )
    require(caps["ok"], "TOOL_MISSING", f"剪辑环境缺少 {caps['missing']}")
    takes = media_for_cut(db, backend, keys)
    require(0 <= cache_mib <= 1048576, "CACHE_BUDGET", "缓存限额超出范围")
    font = available_font()
    signature = fingerprint(
        {
            "engine": __version__,
            "project": f.revision,
            "backend": backend,
            "chapter": chapter,
            "selected": {k: [r["id"], r["checksum"]] for k, r in takes.items()},
            "burn": bool(burn),
            "otio": bool(otio),
            "voices": voices,
            "stems": bool(stems),
            "subtitle_lang": subtitle_lang,
            "tools": caps["tools"],
            "font": font if burn else None,
            "host": caps["platform"],
            "local_voice_config": os.environ.get("H3_QWEN_TTS") if not sim else None,
        }
    )
    if reuse and cache_mib:
        verified = _reuse(db, backend, chapter, signature)
        if verified:
            return verified
    if otio:
        from .timeline import require_otio

        require_otio()
    post_inputs = {}
    for key in keys:
        if f.shots[key]["speech"]["mode"] == "native":
            timing = alignment_path(f.root, key, takes[key]["checksum"])
            post_inputs[timing.relative_to(f.root).as_posix()] = (
                digest(timing) if timing.is_file() else None
            )
    edl = layout(f, takes, chapter)
    tracks = _soundtracks(f)
    for item in tracks.values():
        post_inputs[item["file"].relative_to(f.root).as_posix()] = item["sha256"]
    size = f.canvas(sim)
    edl.update(
        backend=backend,
        size=list(size),
        tracks={k: {a: b for a, b in v.items() if a != "file"} for k, v in tracks.items()},
    )
    export_id = uid("cut_")
    folder = inside(f.root, "cuts/" + export_id)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".cut-", dir=folder.parent) as temp:
        work = Path(temp).resolve()
        final = work / "out"
        final.mkdir()
        bus, missing = _speech(f, edl, work, sim, voices, post_inputs)
        effects = effect_bus(f, edl, work, post_inputs)
        subtitles, caption_issues = write_tracks(f, edl, size, final, subtitle_lang)
        missing.extend(caption_issues)
        if burn and subtitles:
            burn_copy(work, subtitles, font)
        settings = {
            "backend": backend,
            "size": size,
            "tools": caps["tools"],
            "encode": INTERMEDIATE,
            "min_spoken_lufs": f.policy["min_spoken_lufs"],
        }
        conform = Conform(f.root, edl["clips"], work, settings, mib=cache_mib, progress=progress)

        def render_shot(e):
            return _segment(inside(f.root, e["path"]), e, size, work, sim, f.policy, f)

        (merged, frames, *_), levels = conform.render(render_shot, _merge)
        require(frames == edl["frames"], "FRAMES", "内部时间轴长度不一致")
        out = final / "film.mp4"
        _master(merged, bus, tracks, edl, out, burn and subtitles, font or "Arial", work, effects, stems)
        active_audio = [
            e for e in edl["clips"] if e["line"]["mode"] != "mute" and not e.get("raw_silent")
        ]
        expected = sum("origin" not in e for e in active_audio)
        report = check_master(
            out,
            frames,
            subtitles,
            levels,
            f.policy,
            expected_measures=expected,
            needs_sound=bool(active_audio or tracks or bus or effects),
        )
        report["stems"] = {}
        for label, name in edl["stems"].items():
            stem = probe(final / name, count=True)
            count = round((stem["a_seconds"] or 0) * 48000)
            require(
                stem["audio"] == "flac"
                and stem["channels"] == 2
                and stem["hz"] == 48000
                and count == frames * SAMPLES,
                "STEM_DURATION",
                f"{name} 格式或时长不符",
            )
            report["stems"][label] = {"samples": count, "sample_rate": 48000, "channels": 2}
        report["picture"] = scan_picture(merged, edl)
        report["waveform"] = waveform(out, frames)
        report["voice_windows"], voice_problems = scan_native(f.root, edl)
        report["issues"] = sorted(
            set(report["issues"] + missing + report["picture"]["issues"] + voice_problems)
        )
        report["verdict"] = verdict(report["issues"])
        report["sample_frames"] = sheet(out, final / "overview.jpg", report["media"]["frames"])
        edl["burned"] = bool(burn and subtitles)
        save(final / "timeline.json", edl)
        save(final / "qc.json", report)
        if otio:
            write_otio(edl, final / "timeline.otio", f.root)
        state = ("SIMULATION" if sim else "REVIEW") if report["verdict"] == "PASS" else "HOLD"
        files = {p.name: digest(p) for p in final.iterdir()}
        record = {
            "folder": folder.relative_to(f.root).as_posix(),
            "id": export_id,
            "revision": f.revision,
            "backend": backend,
            "created": now(),
            "state": state,
            "files": files,
            "chapter": chapter,
            "technical": report["verdict"],
            "subtitle_lang": subtitle_lang,
            "stems": edl["stems"],
            "issues": report["issues"],
            "frames": frames,
            "takes": {k: r["id"] for k, r in takes.items()},
            "post_inputs": post_inputs,
            "cache": conform.stats,
            "edit_key": signature,
            "simulation": sim,
        }
        save(final / "cut.json", record)
        require(Film.load(f.root).revision == f.revision, "PLAN_CHANGED", "剪辑期间剧本发生变化")
        require(db.post_current(record), "INPUT_DRIFT", "剪辑期间人声、配乐或时间戳发生变化")
        media_for_cut(db, backend, keys)
        require(not folder.exists(), "EXISTS", "已存在同名导出")
        os.rename(final, folder)
        db.record_export(backend, record)
    return {
        **record,
        "ok": state != "HOLD",
        "video": str(folder / "film.mp4"),
        "qc": report,
        "reused_export": False,
    }


def verify_cut(db, key):
    record = db.export(key)
    folder = inside(db.root, record["folder"])
    require(read_json(inside(folder, "cut.json")) == record, "TAMPERED", "剪辑清单与制作记录不一致")
    for name, sha in record["files"].items():
        path = inside(folder, name)
        require(path.is_file() and digest(path) == sha, "TAMPERED", f"{key} 的 {name} 缺失或已改变")
    return record, folder


def deliver(db, key, *, reviewer, checks, video_sha):
    """A published local delivery requires explicit, hash-bound editorial evidence."""
    r, folder = verify_cut(db, key)
    require(
        not r["simulation"] and r["state"] == "REVIEW", "NO_RELEASE", "预演或未通过检查的剪辑不能交付"
    )
    require(
        r["files"]["film.mp4"] == video_sha and set(checks) == set(REVIEW) and reviewer.strip(),
        "REVIEW",
        "需要当前视频的完整校验值、审片人以及所有验收项",
        required=list(REVIEW),
    )
    require(r["revision"] == db.film.revision, "STALE", "当前剧本已变化，请重新导出")
    require(db.post_current(r), "STALE", "配音、配乐、环境声或对齐文件已变化，请重新剪辑")
    rows = media_for_cut(db, r["backend"], r["takes"])
    require(all(rows[k]["id"] == tid for k, tid in r["takes"].items()), "STALE", "已更换采用镜头")
    dest = inside(db.root, "deliveries/" + key)
    require(not dest.exists(), "EXISTS", "该版本已交付，原文件保留")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        payload = Path(tmp) / "release"
        payload.mkdir()
        for name, sha in r["files"].items():
            shutil.copyfile(folder / name, payload / name)
            require(digest(payload / name) == sha, "CHANGED", "交付复制错误")
        save(
            payload / "acceptance.json",
            {"cut": r, "reviewer": reviewer, "confirmed": list(checks), "utc": now()},
        )
        os.rename(payload, dest)
    with db.db:
        db.event(
            "delivery",
            {
                "cut": key,
                "reviewer": reviewer,
                "video_sha": video_sha,
                "evidence_sha": digest(dest / "acceptance.json"),
            },
        )
    return {"state": "DELIVERED", "video": str(dest / "film.mp4")}
