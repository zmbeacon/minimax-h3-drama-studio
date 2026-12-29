"""Local speech providers and content-bound alignment. No credentials or automatic downloads."""

from __future__ import annotations

import functools
import importlib
import math
import os
import platform
import re
import shutil
import tempfile
import wave
from pathlib import Path

from . import FPS, SAMPLE_RATE
from .media import LOCAL, audio_test, command, ff, meter, probe
from .util import StudioError, digest, fingerprint, inside, read_json, require, save, staged_file

SAMPLES = SAMPLE_RATE // FPS

# No user text is interpolated into this program. Payloads are separate UTF-8 files.
SAPI = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$job = Get-Content -Raw -Encoding UTF8 -LiteralPath .\voice.json | ConvertFrom-Json
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $list = @($voice.GetInstalledVoices() | Where-Object { $_.Enabled } |
    ForEach-Object { $_.VoiceInfo } | Where-Object { $_.Culture.Name -like ($job.locale + '*') })
  if ($job.name) {
    $list = @($list | Where-Object { $_.Name -eq $job.name })
  }
  if (!$list.Count) { throw "No matching locally installed speech voice" }
  $voice.SelectVoice($list[0].Name)
  $voice.Rate = $job.rate
  $voice.SetOutputToWaveFile([string]$job.file)
  $voice.Speak([string]$job.text)
} finally { $voice.Dispose() }
"""


def say_system(text, language, path, *, name=None, role=""):
    lang = "zh" if language == "Chinese" else "en"
    sys = platform.system()
    if sys == "Windows":
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            save(
                Path(tmp) / "voice.json",
                {
                    "text": text,
                    "name": name,
                    "locale": lang,
                    "rate": -1 if role == "shan" else 0,
                    "file": str(path.resolve()),
                },
            )
            command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SAPI], cwd=tmp)
    elif sys == "Darwin":
        args = [
            "say",
            "-v",
            name or ("Tingting" if lang == "zh" else "Samantha"),
            "-o",
            path,
            "--file-format=WAVE",
            "--data-format=LEI16@24000",
            "-f",
            "-",
        ]
        command(args, input_bytes=text.encode())
    else:
        require(shutil.which("espeak-ng"), "NO_SYSTEM_VOICE", "系统语音需要本地 espeak-ng")
        command(
            ["espeak-ng", "-v", name or ("cmn" if lang == "zh" else "en"), "-w", path, "--stdin"],
            input_bytes=text.encode(),
        )


def _weights(var):
    directory = os.environ.get(var, "")
    require(directory and Path(directory).is_dir(), "WEIGHTS", f"请把 {var} 指向已授权的本机模型目录")
    return str(Path(directory).resolve())


def _lazy(name):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        return importlib.import_module(name)
    except ImportError as e:
        raise StudioError("OPTIONAL_PACKAGE", f"当前 Python 环境缺少可选依赖 {name}。{e}") from e


@functools.lru_cache(maxsize=2)
def _model(key, location, aligner=None):
    options = {"device_map": "cpu", "dtype": _lazy("torch").float32}
    if key == "tts":
        cls = _lazy("qwen_tts").Qwen3TTSModel
    else:
        cls = _lazy("qwen_asr").Qwen3ASRModel
        options = {**options, "forced_aligner": aligner, "forced_aligner_kwargs": options}
    return cls.from_pretrained(location, **options)


def say_qwen(text, language, path, name, direction):
    model = _model("tts", _weights("H3_QWEN_TTS"))
    voices = model.get_supported_speakers()
    require(name and name.lower() in [v.lower() for v in voices], "VOICE", f"请选择预置声线 {voices}")
    arr, rate = model.generate_custom_voice(
        text=text, language=language, speaker=name, instruct=direction
    )
    _lazy("soundfile").write(str(path), arr[0], rate)


def spoken_text(text):
    return re.sub(r"[\W_]+", "", text).casefold()


def transcribe(path, language):
    model = _model("asr", _weights("H3_QWEN_ASR"), _weights("H3_QWEN_ALIGN"))
    result = model.transcribe(audio=str(path.resolve()), language=language, return_time_stamps=True)[0]
    words = [
        {"text": w.text, "start": float(w.start_time), "end": float(w.end_time)}
        for w in result.time_stamps
    ]
    return {"text": result.text, "words": words}


def alignment_path(root, key, sha):
    return inside(root, f".h3/alignment/{key}-{sha}.json")


def write_alignment(film, key, take, *, recognize=transcribe):
    """Analyze audio before viewing the script. Forced alignment alone cannot detect missing words."""
    shot = film.shots[key]
    v = shot["speech"]
    require(v["mode"] == "native", "MODE", "只对原生台词使用口播核对")
    path = inside(film.root, take["path"])
    require(digest(path) == take["checksum"], "CHANGED", "镜头已改变")
    folder = inside(film.root, ".h3/alignment")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        wav = Path(temp) / "speech.wav"
        ff([*LOCAL, "-i", path, "-vn", "-ar", "16000", "-ac", "1", wav])
        data = recognize(wav, v.get("language", film.data.get("language", "Chinese")))
    doc = {**data, "sha256": take["checksum"], "source": "qwen-asr"}
    bounds = verify_words(doc, v["text"], take["checksum"], shot)
    save(alignment_path(film.root, key, take["checksum"]), doc, replace=True)
    return {"unit": key, "range": bounds, "text": doc["text"]}


def verify_words(data, script, sha, shot):
    require(data.get("sha256") == sha and data.get("words"), "ALIGNMENT", "时间戳缺失或与当前素材不匹配")
    require(
        spoken_text(data["text"]) == spoken_text(script) and spoken_text(script),
        "LINE_MISMATCH",
        "识别到的台词与剧本不符，请复听复核",
    )
    words = data["words"]
    require(
        isinstance(words, list)
        and all(
            isinstance(w, dict)
            and isinstance(w.get("text"), str)
            and type(w.get("start")) in (int, float)
            and type(w.get("end")) in (int, float)
            for w in words
        ),
        "ALIGNMENT",
        "缺少有效字词及起止时间",
    )
    require(
        spoken_text("".join(w["text"] for w in words)) == spoken_text(script),
        "LINE_MISMATCH",
        "有台词未包含在对齐结果中",
    )
    prev = 0
    for w in words:
        require(
            0 <= prev <= w["start"] < w["end"] and math.isfinite(w["end"]), "ALIGNMENT", "字词时间戳有误"
        )
        prev = w["end"]
    a = math.floor(words[0]["start"] * FPS) - shot.get("trim", 0)
    b = math.ceil(prev * FPS) - shot.get("trim", 0)
    require(
        0 <= a < b <= shot["frames"] - shot.get("overlap", 0) - shot.get("fade_out", 0),
        "WORD_CUT",
        "对白会被剪切或覆盖",
    )
    return a, b


def local_cue(film, shot, take):
    v = shot["speech"]
    loc = alignment_path(film.root, shot["id"], take["checksum"])
    if v["mode"] == "native" and loc.exists():
        a, b = verify_words(read_json(loc), v["text"], take["checksum"], shot)
        return a, b, "aligned"
    return (
        v.get("cue_in", 0),
        v.get("cue_out", shot["frames"] - shot.get("overlap", 0) - shot.get("fade_out", 0)),
        "manual" if "cue_in" in v and "cue_out" in v else "estimate",
    )


def source_voice(film, shot, *, proxy=False):
    v = shot["speech"]
    lang = v.get("language", film.data.get("language", "Chinese"))
    method = "system" if proxy else v.get("source", "recording")
    name = v.get("voice_name")
    if method == "recording":
        return film.media(v["asset"])
    tag = fingerprint(
        [
            method,
            lang,
            name,
            v.get("delivery"),
            v.get("actor"),
            v["text"],
            platform.system(),
            os.environ.get("H3_QWEN_TTS") if method == "qwen" else None,
        ]
    )
    path = inside(film.root, f".h3/speech/{tag}.wav")
    if not path.exists():
        with staged_file(path) as tmp:
            if method == "system":
                try:
                    say_system(
                        v["text"],
                        lang,
                        tmp,
                        name=name if v.get("source") == "system" else None,
                        role=v.get("actor", ""),
                    )
                except StudioError as exc:
                    raise StudioError(
                        "NO_SYSTEM_VOICE", f"{shot['id']} 本机缺少可用的 {lang} 语音", reason=str(exc)
                    ) from exc
            else:
                say_qwen(v["text"], lang, tmp, name, v.get("delivery", ""))
            require(
                not audio_test(meter(tmp), minimum=-50), "SILENT_VOICE", f"{shot['id']} 合成音轨不可用"
            )
    return path


def prepare_voice(src, dest, max_frames, gain_db=0, *, pitch=1.0):
    """Never clip words to fit a slot. Allow only a small, measured rate adjustment."""
    seconds = probe(src)["seconds"]
    require(seconds and seconds > 0.1, "NO_AUDIO", "外部台词无有效音轨")
    ratio = seconds * FPS / max_frames
    speed = max(1.0, ratio + 0.025 if ratio > 0.97 else 1.0)
    require(speed <= 1.15, "VO_TOO_LONG", "当前对白放不进预留位置，请缩短台词或延长镜头")
    require(not audio_test(meter(src), minimum=-55), "SILENT_VOICE", "独立对白无可用音频")
    require(0.8 <= pitch <= 1.2, "PITCH", "预演变声参数越界")
    shift = f"aresample=48000,asetrate={round(pitch * 48000)},aresample=48000," if pitch != 1 else ""
    chain = f"{shift}atempo={speed / pitch:.6f},loudnorm=I=-17:TP=-2.5:LRA=8,volume={gain_db}dB,aresample=48000"
    ff([*LOCAL, "-i", src, "-vn", "-af", chain, "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", dest])
    stats = meter(dest)
    require(not audio_test(stats, minimum=-45, maximum=-0.1), "VO_LEVEL", "对白电平超限或缺失")
    with wave.open(str(dest), "rb") as audio:
        length = math.ceil(audio.getnframes() / SAMPLES)
    require(0 < length <= max_frames, "VO_TOO_LONG", "对白越过镜头边界，不能截断")
    return length, stats


def voice_bus(parts, total, dest):
    """Stream one stereo dialogue bus, in sample space even for hour-long edits."""
    cursor = 0
    with wave.open(str(dest), "wb") as out:
        out.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))

        def gap(stop):
            nonlocal cursor
            require(stop >= cursor, "VOICE_OVERLAP", "对白音轨重叠或超出时间轴")
            while cursor < stop:
                n = min(SAMPLE_RATE, stop - cursor)
                out.writeframesraw(b"\x00" * (4 * n))
                cursor += n

        for start, path in parts:
            gap(start * SAMPLES)
            with wave.open(str(path), "rb") as src:
                require(
                    src.getparams()[:3] == (2, 2, SAMPLE_RATE),
                    "VOICE_FORMAT",
                    "配音需要 48 kHz 双声道 PCM16",
                )
                while data := src.readframes(SAMPLE_RATE):
                    out.writeframesraw(data)
                    cursor += len(data) // 4
        gap(total * SAMPLES)
