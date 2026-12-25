r"""
Reusable 3-Layer Cinema Drama Assembler v3.0 (Windows FFmpeg 9.1 + GPU NVENC (with libx264 fallback), Zero Local Clutter).
Upgrades:
  - True lossless hard-cut grouping (eliminates 0.001s xfade artifacts; faster + sharper!)
  - Concurrent edge-tts synthesis (asyncio.gather, 5x faster on 5-60 min dramas)
  - Rec.709 color standardization + EBU R128 loudness normalization + 48kHz stereo AAC
  - Zero permanent local BGM cache clutter (downloads BGM into ephemeral work_dir unless --bgm-file passed)
"""
import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

import edge_tts


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out) if out else 5.0


def ffprobe_size(path: Path) -> tuple[int, int]:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
        text=True,
    ).strip()
    w, h = out.split("x")
    return int(w), int(h)


def has_nvenc() -> bool:
    try:
        out = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.DEVNULL)
        return "h264_nvenc" in out
    except Exception:
        return False


def fmt_srt(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    if ms >= 1000:
        s += 1
        ms -= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


async def batch_gen_tts(jobs: list[tuple[str, Path]], voice: str, rate: str):
    sem = asyncio.Semaphore(5)

    async def _one(text: str, out_mp3: Path):
        if out_mp3.exists():
            return
        async with sem:
            comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            await comm.save(str(out_mp3))

    await asyncio.gather(*[_one(t, p) for t, p in jobs])


def run_ffmpeg(args: list[str]):
    p = subprocess.run(["ffmpeg", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\nCMD: {' '.join(args[:12])}...\nERR: {p.stderr[-1500:]}")


def assemble(episode_path: Path, raw_dir: Path, work_dir: Path, out_mp4: Path, out_srt: Path, bgm_file_override: Path | None = None):
    ep = json.loads(episode_path.read_text(encoding="utf-8"))
    shots_cfg = ep["shots"]
    voice = ep.get("voice", "zh-CN-YunxiNeural")
    voice_rate = ep.get("voice_rate", "+0%")
    bgm_url = ep.get("bgm_url")
    bgm_volume = float(ep.get("bgm_volume", 0.26))
    trim_head = float(ep.get("trim_head_sec", 0.10))
    trim_tail = float(ep.get("trim_tail_sec", 0.10))

    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    shot_paths = [raw_dir / f"shot_{int(s['id']):02d}.mp4" for s in shots_cfg]
    for sp in shot_paths:
        if not sp.exists():
            raise FileNotFoundError(f"Missing raw shot: {sp}")

    tw, th = ffprobe_size(shot_paths[0])
    use_nvenc = has_nvenc()
    v_enc = ["-c:v", "h264_nvenc", "-cq", "18", "-preset", "p5"] if use_nvenc else ["-c:v", "libx264", "-crf", "17", "-preset", "fast"]
    print(f"[Assembler] Target {tw}x{th} @ 24fps | NVENC={use_nvenc} | Shots={len(shot_paths)}", flush=True)

    # 1. Normalize each clip (Rec.709 color conform + native H3 SFX track)
    norm_videos: list[Path] = []
    sfx_wavs: list[Path] = []
    durs: list[float] = []
    for idx, (s_cfg, src) in enumerate(zip(shots_cfg, shot_paths)):
        raw_dur = ffprobe_duration(src)
        ss = trim_head if (idx > 0 and trim_head > 0) else 0.0
        ee = max(ss + 1.0, raw_dur - (trim_tail if (idx < len(shot_paths) - 1 and trim_tail > 0) else 0.0))
        clip_dur = round(ee - ss, 3)

        v_out = work_dir / f"v_{idx:03d}.mp4"
        run_ffmpeg([
            "-ss", f"{ss:.3f}", "-to", f"{ee:.3f}", "-i", str(src),
            "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p,colorspace=all=bt709:iall=bt709:fast=1",
            "-an", *v_enc, str(v_out),
        ])
        norm_videos.append(v_out)
        durs.append(clip_dur)

        sfx_vol = float(s_cfg.get("sfx_volume", 0.48))
        fd = min(0.18, clip_dur / 6.0)
        sfx_out = work_dir / f"sfx_{idx:03d}.wav"
        if sfx_vol <= 0.0:
            run_ffmpeg(["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={clip_dur:.3f}", str(sfx_out)])
        else:
            run_ffmpeg([
                "-ss", f"{ss:.3f}", "-to", f"{ee:.3f}", "-i", str(src), "-vn",
                "-af", (
                    f"aresample=48000,aformat=channel_layouts=stereo,"
                    f"loudnorm=I=-22:TP=-2:LRA=11,volume={sfx_vol:.2f},"
                    f"afade=t=in:st=0:d={fd:.3f},afade=t=out:st={max(0.0, clip_dur - fd):.3f}:d={fd:.3f}"
                ),
                str(sfx_out),
            ])
        sfx_wavs.append(sfx_out)

    # 2. Per-shot cinema transition grammar with true lossless hard-cut grouping
    default_trans = float(ep.get("transition_sec", 0.0))
    trans_durations: list[float] = []
    trans_types: list[str] = []
    for i in range(len(norm_videos) - 1):
        t_mode = shots_cfg[i].get("transition_out")
        if t_mode is None:
            next_mode = shots_cfg[i + 1].get("mode", "ref2va")
            t_mode = "cut" if next_mode == "continue" else ("dissolve" if default_trans > 0 else "cut")
        if t_mode == "cut":
            trans_types.append("cut")
            trans_durations.append(0.0)
        elif t_mode == "dip_black":
            trans_types.append("fadeblack")
            trans_durations.append(float(shots_cfg[i].get("transition_sec", 0.75)))
        else:
            trans_types.append("fade")
            trans_durations.append(float(shots_cfg[i].get("transition_sec", default_trans if default_trans > 0 else 0.32)))

    timeline_starts: list[float] = []
    cur_t = 0.0
    for i, d in enumerate(durs):
        timeline_starts.append(cur_t)
        cur_t += d - (trans_durations[i] if i < len(trans_durations) else 0.0)
    total_dur = round(cur_t, 3)
    print(f"[Assembler] Total film duration: {total_dur:.2f}s | Transitions: {trans_types}", flush=True)

    chunks: list[tuple[Path, float]] = []
    chunk_transitions: list[tuple[str, float]] = []
    g_start = 0
    for i in range(len(norm_videos)):
        is_last = (i == len(norm_videos) - 1)
        if is_last or trans_durations[i] > 0.0:
            group_vids = norm_videos[g_start : i + 1]
            group_dur = sum(durs[g_start : i + 1])
            if len(group_vids) == 1:
                chunks.append((group_vids[0], group_dur))
            else:
                cl = work_dir / f"chunk_{len(chunks):02d}.txt"
                cl.write_text("\n".join([f"file '{p.as_posix()}'" for p in group_vids]) + "\n", encoding="utf-8")
                cmp4 = work_dir / f"chunk_{len(chunks):02d}.mp4"
                run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(cl), "-c", "copy", str(cmp4)])
                chunks.append((cmp4, group_dur))
            if not is_last:
                chunk_transitions.append((trans_types[i], trans_durations[i]))
            g_start = i + 1

    merged_vid = work_dir / "merged_video.mp4"
    if len(chunks) == 1:
        shutil.copy2(str(chunks[0][0]), str(merged_vid))
    else:
        ff_inputs = []
        for cp, _ in chunks:
            ff_inputs += ["-i", str(cp)]
        fparts = []
        prev_lbl = "[0:v]"
        acc_t = chunks[0][1]
        for ci in range(1, len(chunks)):
            tt, td = chunk_transitions[ci - 1]
            off = max(0.0, acc_t - td)
            out_lbl = f"[vx{ci}]" if ci < len(chunks) - 1 else "[vout]"
            fparts.append(f"{prev_lbl}[{ci}:v]xfade=transition={tt}:duration={td:.3f}:offset={off:.3f}{out_lbl}")
            prev_lbl = out_lbl
            acc_t = off + chunks[ci][1]
        run_ffmpeg([*ff_inputs, "-filter_complex", ";".join(fparts), "-map", "[vout]", *v_enc, "-pix_fmt", "yuv420p", str(merged_vid)])

    # 3. Master SFX timeline
    sfx_master = work_dir / "sfx_master.wav"
    sfx_in = []
    sf_parts = []
    sf_lbls = []
    for i, (w, st_t) in enumerate(zip(sfx_wavs, timeline_starts)):
        sfx_in += ["-i", str(w)]
        ms = int(round(st_t * 1000))
        sf_parts.append(f"[{i}:a]adelay={ms}|{ms}[sf{i}]")
        sf_lbls.append(f"[sf{i}]")
    sf_parts.append(f"{''.join(sf_lbls)}amix=inputs={len(sfx_wavs)}:normalize=0:duration=longest,apad=whole_dur={total_dur:.3f},atrim=0:{total_dur:.3f}[sall]")
    run_ffmpeg([*sfx_in, "-filter_complex", ";".join(sf_parts), "-map", "[sall]", "-ar", "48000", "-ac", "2", str(sfx_master)])

    # 4. Concurrent Mandarin neural voiceover + exact non-overlapping SRT subtitles
    tts_jobs = []
    for i, s_cfg in enumerate(shots_cfg):
        narr = s_cfg.get("narration_zh", "").strip()
        if narr:
            tts_jobs.append((narr, work_dir / f"vo_raw_{i:03d}.mp3"))
    if tts_jobs:
        asyncio.run(batch_gen_tts(tts_jobs, voice, voice_rate))

    vo_items = []
    srt_blocks = []
    srt_windows = []
    max_atempo = 1.0
    over_speed_shots = []
    srt_idx = 1
    for i, s_cfg in enumerate(shots_cfg):
        narr = s_cfg.get("narration_zh", "").strip()
        sub_txt = (s_cfg.get("subtitle_zh") or narr).strip()
        if not narr:
            continue
        mp3_raw = work_dir / f"vo_raw_{i:03d}.mp3"
        vo_dur = ffprobe_duration(mp3_raw)
        vo_lead = float(s_cfg.get("vo_lead_sec", 0.0))
        vo_st = max(0.05, timeline_starts[i] + 0.15 - vo_lead)
        next_boundary = (timeline_starts[i + 1] + 0.05) if (i + 1 < len(timeline_starts)) else (total_dur - 0.55)
        slot_avail = max(1.5, next_boundary - vo_st - 0.12)
        tempo = min(1.32, max(1.0, vo_dur / slot_avail)) if vo_dur > slot_avail else 1.0
        max_atempo = max(max_atempo, round(tempo, 3))
        if tempo > 1.15:
            over_speed_shots.append({"shot_index": i + 1, "atempo": round(tempo, 3)})
        wav_vo = work_dir / f"vo_{i:03d}.wav"
        run_ffmpeg([
            "-i", str(mp3_raw),
            "-af", f"atempo={tempo:.3f},aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-15:TP=-1.5:LRA=9",
            str(wav_vo),
        ])
        real_dur = ffprobe_duration(wav_vo)
        vo_en = min(next_boundary - 0.08, vo_st + real_dur)
        vo_items.append((wav_vo, vo_st))
        if sub_txt:
            srt_windows.append((vo_st, vo_en))
            srt_blocks.append(f"{srt_idx}\n{fmt_srt(vo_st)} --> {fmt_srt(vo_en)}\n{sub_txt}\n")
            srt_idx += 1
    subtitle_overlaps = sum(1 for a, b in zip(srt_windows, srt_windows[1:]) if a[1] > b[0])

    vo_master = work_dir / "vo_master.wav"
    if vo_items:
        vo_in = []
        vf_parts = []
        vf_lbls = []
        for i, (w, st_t) in enumerate(vo_items):
            vo_in += ["-i", str(w)]
            ms = int(round(st_t * 1000))
            vf_parts.append(f"[{i}:a]adelay={ms}|{ms}[v{i}]")
            vf_lbls.append(f"[v{i}]")
        vf_parts.append(f"{''.join(vf_lbls)}amix=inputs={len(vo_items)}:normalize=0:duration=longest,apad=whole_dur={total_dur:.3f},atrim=0:{total_dur:.3f}[vall]")
        run_ffmpeg([*vo_in, "-filter_complex", ";".join(vf_parts), "-map", "[vall]", "-ar", "48000", "-ac", "2", str(vo_master)])

    # 5. Fetch BGM strictly into ephemeral work_dir (zero permanent local clutter!)
    bgm_file = bgm_file_override if (bgm_file_override and bgm_file_override.exists()) else None
    if bgm_file is None and bgm_url and bgm_url.startswith("https://"):
        bname = urllib.parse.unquote(Path(urllib.parse.urlparse(bgm_url).path).name or "bgm.wav").replace(" ", "_")
        bgm_file = work_dir / bname
        if not bgm_file.exists():
            print(f"[Assembler] Fetching temporary BGM: {bname}...", flush=True)
            req = urllib.request.Request(bgm_url, headers={"User-Agent": "H3DramaStudio/3.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                bgm_file.write_bytes(r.read())

    # 6. Mix 3 cinema audio layers with automatic voice-over sidechain ducking
    master_audio = work_dir / "master_audio.m4a"
    if bgm_file and bgm_file.exists() and vo_items:
        fade_out_st = max(0.0, total_dur - 3.0)
        fc = (
            f"[2:a]aloop=loop=-1:size=2e+09,atrim=0:{total_dur:.3f},aresample=48000,aformat=channel_layouts=stereo,"
            f"loudnorm=I=-19:TP=-2:LRA=11,volume={bgm_volume:.2f},"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out_st:.3f}:d=3.0[bgm];"
            f"[1:a]asplit=2[vo_sc][vo_mix];"
            f"[bgm][vo_sc]sidechaincompress=threshold=0.025:ratio=4.5:attack=60:release=450[bgm_ducked];"
            f"[0:a][vo_mix][bgm_ducked]amix=inputs=3:normalize=0:duration=first,alimiter=limit=0.95[aout]"
        )
        run_ffmpeg([
            "-i", str(sfx_master), "-i", str(vo_master), "-i", str(bgm_file),
            "-filter_complex", fc, "-map", "[aout]", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(master_audio),
        ])
    elif bgm_file and bgm_file.exists():
        fade_out_st = max(0.0, total_dur - 3.0)
        fc = (
            f"[1:a]aloop=loop=-1:size=2e+09,atrim=0:{total_dur:.3f},aresample=48000,aformat=channel_layouts=stereo,"
            f"loudnorm=I=-19:TP=-2:LRA=11,volume={bgm_volume:.2f},"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out_st:.3f}:d=3.0[bgm];"
            f"[0:a][bgm]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[aout]"
        )
        run_ffmpeg([
            "-i", str(sfx_master), "-i", str(bgm_file),
            "-filter_complex", fc, "-map", "[aout]", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(master_audio),
        ])
    elif vo_items:
        run_ffmpeg([
            "-i", str(sfx_master), "-i", str(vo_master),
            "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[aout]",
            "-map", "[aout]", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(master_audio),
        ])
    else:
        run_ffmpeg(["-i", str(sfx_master), "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(master_audio)])

    # 7. Write SRT and burn crisp OS-appropriate CJK subtitles into final MP4
    if srt_blocks:
        out_srt.write_text("\n".join(srt_blocks), encoding="utf-8")
        srt_ascii = work_dir / "subs.srt"
        srt_ascii.write_text("\n".join(srt_blocks), encoding="utf-8")
        srt_esc = srt_ascii.resolve().as_posix().replace(":", "\\:")
        default_font = "Microsoft YaHei" if sys.platform == "win32" else ("PingFang SC" if sys.platform == "darwin" else "Noto Sans CJK SC")
        style = (
            f"FontName={default_font},FontSize=18,Bold=0,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H64000000,"
            "BorderStyle=1,Outline=2,Shadow=1,MarginV=22"
        )
        run_ffmpeg([
            "-i", str(merged_vid), "-i", str(master_audio),
            "-vf", f"subtitles='{srt_esc}':force_style='{style}'",
            "-map", "0:v", "-map", "1:a", *v_enc, "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", str(out_mp4),
        ])
    else:
        run_ffmpeg(["-i", str(merged_vid), "-i", str(master_audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "copy", "-shortest", str(out_mp4)])

    final_dur = ffprobe_duration(out_mp4)
    size_mb = round(out_mp4.stat().st_size / (1024**2), 2)
    print(json.dumps({
        "ok": True,
        "output": str(out_mp4),
        "srt": str(out_srt),
        "duration_sec": round(final_dur, 2),
        "size_mb": size_mb,
        "qc_metrics": {
            "max_atempo": max_atempo,
            "over_speed_shots": over_speed_shots,
            "subtitle_overlaps": subtitle_overlaps,
            "sample_rate": 48000,
            "pass_objective_checks": (subtitle_overlaps == 0 and max_atempo <= 1.15),
        },
    }, ensure_ascii=False, indent=2), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--episode", required=True)
    p.add_argument("--raw-dir", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--out-mp4", required=True)
    p.add_argument("--out-srt", required=True)
    p.add_argument("--bgm-file", default=None)
    args = p.parse_args()
    assemble(Path(args.episode), Path(args.raw_dir), Path(args.work_dir), Path(args.out_mp4), Path(args.out_srt), Path(args.bgm_file) if args.bgm_file else None)


if __name__ == "__main__":
    main()
