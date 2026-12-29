"""Shot-relative foley. Decode only the selected portions, mix a bounded block at a time."""

from __future__ import annotations

import sys
import wave
from array import array

from . import SAMPLE_RATE
from .media import LOCAL, check_asset, ff, peak_db
from .speech import SAMPLES
from .util import digest, require


def _decode(source, work, index, item):
    dest = work / f"effect_{index}.wav"
    start = item.get("in", 0) * SAMPLES
    requested = item.get("frames")
    # One sample past the maximum distinguishes an overlong file from an exact one.
    length = requested * SAMPLES if requested else 60 * SAMPLE_RATE + 1
    ff(
        [
            *LOCAL,
            "-i",
            source,
            "-map",
            "0:a:0",
            "-af",
            f"aresample={SAMPLE_RATE},atrim=start_sample={start}:end_sample={start + length},asetpts=N/SR/TB",
            "-c:a",
            "pcm_s16le",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            dest,
        ]
    )
    with wave.open(str(dest)) as wav:
        count = wav.getnframes()
    require(
        count and count <= 60 * SAMPLE_RATE and (not requested or count == length),
        "EFFECT_RANGE",
        f"{item['asset']} 音效超过素材长度或 60 秒，请指定可用区间",
    )
    require(peak_db(dest) > -80, "BAD_AUDIO", f"{item['asset']} 截取的音效区间无有效峰值")
    return dest, count


def _pcm(pcm):
    data = array("h", pcm)
    if sys.byteorder == "big":
        data.byteswap()
    return data


def _mix(events, total, out):
    """Accumulate in integer space with headroom. Refuse a clipped FX submix."""
    active = []
    cursor = 0
    ordered = sorted(events, key=lambda x: x[0])
    with wave.open(str(out), "wb") as bus:
        bus.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        for pos in range(0, total, SAMPLE_RATE):
            stop = min(total, pos + SAMPLE_RATE)
            active = [e for e in active if e[1] > pos]
            while cursor < len(ordered) and ordered[cursor][0] < stop:
                active.append(ordered[cursor])
                cursor += 1
            if not active:
                bus.writeframesraw(bytes(4 * (stop - pos)))
                continue
            mix = [0] * (2 * (stop - pos))
            for start, end, src, gain, head, tail, length in active:
                lo = max(pos, start)
                offset = lo - start
                first = 2 * (lo - pos)
                with wave.open(str(src)) as cue:
                    cue.setpos(offset)
                    raw = _pcm(cue.readframes(min(end, stop) - lo))
                for j in range(0, len(raw), 2):
                    tick = offset + j // 2
                    vol = gain
                    if tick < head:
                        vol *= tick / head
                    if tick >= length - tail:
                        vol *= (length - tick - 1) / tail
                    mix[first + j] += round(raw[j] * vol)
                    mix[first + j + 1] += round(raw[j + 1] * vol)
            require(
                min(mix) >= -32768 and max(mix) <= 32767,
                "EFFECT_CLIP",
                f"约 {pos // SAMPLE_RATE} 秒处叠加音效削波，请调低 gain_db",
            )
            pcm = array("h", mix)
            if sys.byteorder == "big":
                pcm.byteswap()
            bus.writeframesraw(pcm.tobytes())


def effect_bus(film, edl, work, post_inputs):
    clips = {clip["shot"]: clip for clip in edl["clips"]}
    total = edl["frames"] * SAMPLES
    sources = {}
    portions = {}
    events = []
    edl["effects"] = []
    for item in film.data.get("effects", []):
        if item["shot"] not in clips:
            continue
        key = item["asset"]
        if key not in sources:
            src = film.media(key)
            check_asset(src, "effect")
            sha = digest(src)
            post_inputs[src.relative_to(film.root).as_posix()] = sha
            sources[key] = src, sha
        src, sha = sources[key]
        spec = sha, item.get("in", 0), item.get("frames")
        if spec not in portions:
            portions[spec] = _decode(src, work, len(portions), item)
        portion, length = portions[spec]
        start = (clips[item["shot"]]["start"] + item["at"]) * SAMPLES
        end = start + length
        head = item.get("fade_in", 0) * SAMPLES
        tail = item.get("fade_out", 0) * SAMPLES
        require(head + tail <= length, "EFFECT_RANGE", f"{key} 音效淡变过长")
        require(
            end <= total or edl.get("chapter"), "EFFECT_END", f"{key} 音效尾部超过整片，请缩短音效或前移"
        )
        end = min(total, end)
        events.append((start, end, portion, 10 ** (item.get("gain_db", 0) / 20), head, tail, length))
        edl["effects"].append(
            {
                **item,
                "start_sample": start,
                "end_sample": end,
                "chapter_trim": end - start < length,
                "sha256": sha,
            }
        )
    if not events:
        return None
    out = work / "effects.wav"
    _mix(events, total, out)
    return out
