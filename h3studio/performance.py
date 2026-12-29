"""Energy-driven alternate drawings for an illustrated rehearsal, not phoneme recognition."""

from __future__ import annotations

import math
import sys
import wave
from array import array

from . import SAMPLE_RATE
from .layers import plane_input
from .media import check_asset, probe
from .speech import SAMPLES
from .util import digest, require


def levels(source):
    """One stereo RMS value per picture frame, measured after voice timing and gain."""
    result = []
    with wave.open(str(source)) as wav:
        require(wav.getparams()[:3] == (2, 2, SAMPLE_RATE), "VOICE_FORMAT", "声音动作层要求双声道 PCM16")
        while block := wav.readframes(SAMPLES):
            signal = array("h", block)
            if sys.byteorder == "big":
                signal.byteswap()
            rms = math.sqrt(sum(x * x for x in signal) / len(signal)) / 32768
            result.append(20 * math.log10(max(1e-6, rms)))
    return result


def ranges(db, offset, frames, threshold, loud):
    """Only audible bins open a shape. A single quiet frame inside a syllable may be bridged."""
    values = [0] * frames
    for i, energy in enumerate(db):
        k = i + offset
        if 0 <= k < frames and energy >= threshold:
            values[k] = 2 if loud and energy >= max(-20, threshold + 8) else 1
    smooth = list(values)
    for i in range(1, frames - 1):
        if values[i - 1] and values[i + 1] and not values[i]:
            smooth[i] = 1
        elif values[i] == 2 and not (values[i - 1] == 2 or values[i + 1] == 2):
            smooth[i] = 1
    result = {"soft": [], "strong": []}
    last = 0
    start = 0
    for i, state in enumerate(smooth + [0]):
        if state != last:
            if last:
                result["strong" if last == 2 else "soft"].append([start, i])
            if state:
                start = i
            last = state
    return result


def prepare_response(film, shot, clip, voice, post_inputs):
    settings = shot["response"]
    layer = next(item for item in shot["layers"] if item["asset"] == settings["follow"])
    src = probe(film.media(settings["follow"]))
    shift = clip["line"]["start"] - clip["start"]
    spans = ranges(
        levels(voice), shift, clip["frames"], settings.get("threshold_db", -36), "strong" in settings
    )
    states = []
    for variant in ("soft", "strong"):
        if variant not in settings:
            continue
        key = settings[variant]
        art = film.media(key)
        sha = digest(art)
        file = art.relative_to(film.root).as_posix()
        post_inputs[file] = sha
        info = check_asset(art, film.assets[key]["kind"])
        require(
            (src["width"], src["height"]) == (info["width"], info["height"]),
            "RESPONSE_SIZE",
            f"{key} 必须与跟随图层同尺寸",
        )
        if spans[variant]:
            states.append({"mode": variant, "asset": key, "sha256": sha, "intervals": spans[variant]})
    clip["response"] = {"source": "voice_rms", "layer": layer, "states": states}


def performance_graph(film, e, size, video):
    """Overlay the active state after raw take selection so a VO edit never reshoots artwork."""
    args = []
    pieces = [f"[0:v:0]{video},format=rgba[face0]"]
    active = e["response"]
    for i, state in enumerate(active["states"], 1):
        media = film.media(state["asset"])
        inputs, plane, x, y, _, _ = plane_input(media, active["layer"], e["frames"], *size, i)
        args.extend(inputs)
        condition = "+".join(f"between(n,{a},{b - 1})" for a, b in state["intervals"])
        pieces.append(plane)
        pieces.append(
            f"[face{i - 1}][plane{i}]overlay=x='({x})-w/2':y='({y})-h/2':"
            f"enable='{condition}':format=auto:eval=frame:shortest=1[face{i}]"
        )
    pieces.append(f"[face{len(active['states'])}]format=yuv420p")
    return args, ";".join(pieces)
