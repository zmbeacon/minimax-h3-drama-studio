"""Offline camera and layer compositing. Only explicit coordinates feed FFmpeg expressions."""

from __future__ import annotations

import math
import tempfile
from itertools import pairwise
from pathlib import Path

from . import FPS
from .media import ENCODE, LOCAL, PROXY_TAG, ff, probe
from .util import StudioError, require


def _curve(start, end, ease):
    """Progress after the first frame and before the last frame, both inclusive."""
    span = max(1, end - start - 1)
    u = f"clip((t*{FPS}-{start})/{span},0,1)"
    if ease == "linear":
        return u
    return f"({u})*({u})*(3-2*({u}))"


def _lerp(a, b, k):
    if float(a) == float(b):
        return f"{a:.9f}"
    return f"({a:.9f}+({b - a:.9f})*({k}))"


def _path(layer, frames, key, scale):
    """Interpolate all channels on a shared clock. Ramps hold outside their interval."""
    first, last = (
        (0, frames) if layer.get("clock") == "shot" else (layer.get("in", 0), layer.get("out", frames))
    )
    end = layer.get("end", layer["start"])
    points = [{**layer["start"], "frame": first}, *layer.get("path", []), {**end, "frame": last - 1}]
    if len(points) == 2:
        k = _curve(first, last, layer.get("ease", "smooth"))
        return _lerp(points[0].get(key, 0) * scale, points[1].get(key, 0) * scale, k)
    expression = [f"{points[0].get(key, 0) * scale:.9f}"]
    for a, b in pairwise(points):
        delta = (b.get(key, 0) - a.get(key, 0)) * scale
        if delta:
            k = _curve(a["frame"], b["frame"] + 1, layer.get("ease", "smooth"))
            expression.append(f"({delta:.9f})*({k})")
    return "+".join(expression)


def plane_input(asset, layer, frames, w, h, i):
    info = probe(asset)
    require(
        info["width"] and info["height"] and info["width"] * info["height"] <= 64000000,
        "LAYER_SIZE",
        "请先缩小超大图层",
    )
    points = [layer["start"], *layer.get("path", []), layer.get("end", layer["start"])]
    rotation = any(pt.get("angle") for pt in points)
    diagonal = math.ceil(math.hypot(info["width"], info["height"]))
    factor = diagonal / info["width"] if rotation else 1
    maximum = max(pt["width"] for pt in points) * w * factor
    require(
        maximum <= 8192
        and (diagonal <= 8192 if rotation else maximum * info["height"] / info["width"] <= 8192),
        "LAYER_SIZE",
        "变换尺寸超过 8192，请缩小图层比例",
    )
    first = layer.get("in", 0)
    last = layer.get("out", frames)
    width = _path(layer, frames, "width", w * factor)
    x = _path(layer, frames, "x", w)
    y = _path(layer, frames, "y", h)
    args = ["-loop", "1", "-framerate", str(FPS), "-t", f"{frames / FPS:.9f}", *LOCAL, "-i", asset]
    vf = f"[{i}:v]format=rgba"
    if layer.get("opacity", 1) != 1:
        vf += f",colorchannelmixer=aa={layer['opacity']:.6f}"
    if fade := layer.get("fade_in"):
        vf += f",fade=in:s={first}:n={fade}:alpha=1"
    if fade := layer.get("fade_out"):
        vf += f",fade=out:s={last - fade}:n={max(1, fade - 1)}:alpha=1"
    if rotation:
        angle = _path(layer, frames, "angle", math.pi / 180)
        vf += f",rotate=angle='{angle}':ow={diagonal}:oh={diagonal}:c=black@0"
    vf += f",scale=w='max(2,round({width}))':h=-1:eval=frame:flags=bicubic,setsar=1[plane{i}]"
    return args, vf, x, y, first, last


def compose(film, job, dest, *, sim=False):
    s = film.shots[job["unit"]]
    w, h = film.canvas(sim, layer=True)
    frames = job["camera"]["length"]
    duration = frames / FPS
    color = s.get("paper", "152C34")
    args = ["-f", "lavfi", "-i", f"color=c=0x{color}:r={FPS}:s={w}x{h}:d={duration:.9f}"]
    filters = ["[0:v]format=rgba[canvas0]"]
    # Each physical plane follows a separate camera path, allowing independent depth and occlusion.
    for i, layer in enumerate(s["layers"], 1):
        asset = film.media(layer["asset"])
        inputs, vf, x, y, first, last = plane_input(asset, layer, frames, w, h, i)
        args.extend(inputs)
        filters.append(vf)
        filters.append(
            f"[canvas{i - 1}][plane{i}]overlay=x='({x})-w/2':y='({y})-h/2':"
            f"enable='between(n,{first},{last - 1})':format=auto:eval=frame:shortest=1[canvas{i}]"
        )
    filters.append(f"[canvas{len(s['layers'])}]format=yuv420p[video]")
    _render(
        args,
        ";".join(filters),
        [
            "-map",
            "[video]",
            "-an",
            "-map_metadata",
            "-1",
            *ENCODE,
            *(PROXY_TAG if sim else []),
            "-frames:v",
            str(frames),
            dest,
        ],
        timeout=max(300, int(duration * 12)),
    )


def _render(args, graph, outputs, timeout):
    """Windows CreateProcess has a finite argv even for shell-free subprocesses."""
    if len(graph) < 18000:
        return ff([*args, "-filter_complex", graph, *outputs], timeout=timeout)
    with tempfile.TemporaryDirectory(dir=Path(outputs[-1]).parent) as temp:
        path = Path(temp).resolve() / "camera.ffscript"
        path.write_text(graph, encoding="ascii")
        try:
            return ff([*args, "-/filter_complex", path, *outputs], timeout=timeout)
        except StudioError as error:
            if "Unrecognized option" not in str(error) and "Option not found" not in str(error):
                raise
            return ff([*args, "-filter_complex_script", path, *outputs], timeout=timeout)
