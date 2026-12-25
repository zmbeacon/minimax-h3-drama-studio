r"""
Local offline post-production toolbox for <STUDIO_ROOT>.
Uses the PC's existing FFmpeg 9.1 (+ NVIDIA NVENC when available)
so fixing subtitle typos, changing BGM, or upscaling 768p->1080p costs
ZERO Colab compute units and ZERO proxy traffic.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True


def probe(video_path: Path) -> dict:
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(video_path)
    ]
    out = subprocess.check_output(cmd, text=True)
    return json.loads(out)


def has_nvenc() -> bool:
    try:
        out = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.DEVNULL)
        return "h264_nvenc" in out
    except Exception:
        return False


def burn_subtitles(video: Path, srt: Path, out: Path, font_size: int = 20):
    srt_esc = srt.resolve().as_posix().replace(":", "\\:")
    default_font = "Microsoft YaHei" if sys.platform == "win32" else ("PingFang SC" if sys.platform == "darwin" else "Noto Sans CJK SC")
    enc = ["-c:v", "h264_nvenc", "-cq", "19", "-preset", "p5"] if has_nvenc() else ["-c:v", "libx264", "-crf", "18", "-preset", "medium"]
    cmd = [
        "ffmpeg", "-y", "-i", str(video),
        "-vf", f"subtitles='{srt_esc}':force_style='FontName={default_font},FontSize={font_size},PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=28'",
        *enc, "-c:a", "copy", str(out)
    ]
    subprocess.run(cmd, check=True)
    print(f"OK: {out}")


def upscale_1080p(video: Path, out: Path):
    info = probe(video)
    vstream = next(s for s in info["streams"] if s["codec_type"] == "video")
    w, h = int(vstream["width"]), int(vstream["height"])
    target = "1920:1080" if w >= h else "1080:1920"
    enc = ["-c:v", "h264_nvenc", "-cq", "18", "-preset", "p6"] if has_nvenc() else ["-c:v", "libx264", "-crf", "17", "-preset", "medium"]
    cmd = [
        "ffmpeg", "-y", "-i", str(video),
        "-vf", f"scale={target}:flags=lanczos,unsharp=5:5:0.6:3:3:0.3",
        *enc, "-c:a", "copy", str(out)
    ]
    subprocess.run(cmd, check=True)
    print(f"OK: {out} ({target})")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    s_info = sub.add_parser("info")
    s_info.add_argument("video")

    s_sub = sub.add_parser("burn-srt")
    s_sub.add_argument("video")
    s_sub.add_argument("srt")
    s_sub.add_argument("out")
    s_sub.add_argument("--font-size", type=int, default=20)

    s_up = sub.add_parser("upscale-1080p")
    s_up.add_argument("video")
    s_up.add_argument("out")

    args = p.parse_args()
    if args.cmd == "info":
        info = probe(Path(args.video))
        streams = [
            {k: s.get(k) for k in ("codec_type", "codec_name", "width", "height", "r_frame_rate", "sample_rate", "channels", "duration")}
            for s in info.get("streams", [])
        ]
        print(json.dumps({"format_duration": info.get("format", {}).get("duration"), "size_mb": round(int(info.get("format", {}).get("size", 0)) / 1024**2, 2), "streams": streams}, ensure_ascii=False, indent=2))
    elif args.cmd == "burn-srt":
        burn_subtitles(Path(args.video), Path(args.srt), Path(args.out), args.font_size)
    elif args.cmd == "upscale-1080p":
        upscale_1080p(Path(args.video), Path(args.out))


if __name__ == "__main__":
    main()
