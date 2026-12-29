"""A small, explicit compiler for ComfyUI's built-in H3 API nodes.

No front-end templates, custom nodes or arbitrary graphs from a packet are executed.
The model list is derived from the very same graph sent to ComfyUI.
"""

from __future__ import annotations

import graphlib
import importlib.resources
import re
from pathlib import Path

from . import FPS
from .film import ASPECTS
from .util import fingerprint, loads, require

LOCK = loads(importlib.resources.files("h3studio").joinpath("resources/h3.lock.json").read_bytes())
WEIGHTS = LOCK["weights"]
MODEL_LOCK = fingerprint(LOCK)
_ALLOWED = {
    "UNETLoader",
    "CLIPLoader",
    "VAELoader",
    "MiniMaxH3ImageConditioning",
    "ConditioningZeroOut",
    "KSampler",
    "VAEDecode",
    "SaveImage",
    "LoadImage",
    "LoadAudio",
    "LoraLoaderModelOnly",
    "MiniMaxH3SigmaShift",
    "MiniMaxH3ReferenceToVideo",
    "MiniMaxH3ImageToVideo",
    "BasicGuider",
    "RandomNoise",
    "KSamplerSelect",
    "BasicScheduler",
    "SamplerCustomAdvanced",
    "VAEDecodeAudio",
    "CreateVideo",
    "SaveVideo",
    "BlockSparseAttention",
}


def weight(k):
    return Path(WEIGHTS[k]["path"]).name


def dependencies(graph):
    names = {weight(k): k for k in WEIGHTS}
    return {
        names[val]
        for node in graph.values()
        for val in node["inputs"].values()
        if isinstance(val, str) and val in names
    }


class Graph:
    def __init__(self):
        self.nodes = {}

    def use(self, kind, **kw):
        require(kind in _ALLOWED, "NODE", f"未知推理节点 {kind}")
        key = str(1 + len(self.nodes))
        self.nodes[key] = {"class_type": kind, "inputs": kw}
        return [key, 0]


def names_for(job):
    return {
        k: job["id"]
        + "_"
        + str(i)
        + (".wav" if job["camera"].get("voice_ref") and i == len(job["camera"]["refs"]) - 1 else ".png")
        for i, k in enumerate(job["camera"]["refs"])
    }


def graph(job):
    """Compile new node IDs in topological order and address exact input slots."""
    spec = job["camera"]
    require(
        spec.get("mode") not in ("archive", "layers"),
        "LOCAL_ONLY",
        "已导入原片和图层镜头不使用云端推理图",
    )
    require(re.fullmatch("t[0-9a-f]{22}", job["id"]), "IDENTITY", "任务编号不匹配")
    out = f"h3studio/{job['id']}"
    g = Graph()
    image = spec["type"] == "image"
    draft = spec.get("quality") == "draft"
    ref = spec.get("mode") == "reference"
    checkpoint = "still" if image else ("fast" if draft else "reference") if ref else "frames"
    model = g.use("UNETLoader", unet_name=weight(checkpoint), weight_dtype="default")
    encoder = g.use("CLIPLoader", clip_name=weight("encoder"), type="minimax", device="default")
    vae = g.use("VAELoader", vae_name=weight("still_vae" if image else "video"))
    source = names_for(job)
    pics = {}
    audio = []
    for key, name in source.items():
        if name.endswith(".wav"):
            audio.append(g.use("LoadAudio", audio=name))
        else:
            pics[key] = g.use("LoadImage", image=name)
    require(
        len(pics) <= (4 if image else 9) and len(audio) <= 1, "CAPACITY", "参考素材超出当前工作流容量"
    )
    common = {"clip": encoder, "vae": vae, "prompt": spec["text"]}
    if image:
        cond = g.use(
            "MiniMaxH3ImageConditioning",
            **common,
            width=1344,
            height=768,
            **{f"images.image_{i}": link for i, link in enumerate(pics.values())},
        )
        negative = g.use("ConditioningZeroOut", conditioning=cond)
        latents = g.use(
            "KSampler",
            model=model,
            positive=cond,
            negative=negative,
            latent_image=[cond[0], 1],
            seed=spec["seed"],
            steps=6,
            cfg=1.0,
            sampler_name="euler",
            scheduler="simple",
            denoise=1.0,
        )
        frame = g.use("VAEDecode", samples=latents, vae=vae)
        g.use("SaveImage", filename_prefix=out, images=frame)
    else:
        w, h = ASPECTS[spec["aspect"]]
        common.update(width=w, height=h, length=spec["length"])
        av = g.use("VAELoader", vae_name=weight("audio"))
        if draft and not ref:
            model = g.use(
                "LoraLoaderModelOnly", model=model, lora_name=weight("turbo"), strength_model=1.0
            )
        model = g.use("MiniMaxH3SigmaShift", model=model, shift_video=12.0, shift_audio=3.0)
        if ref:
            if draft:
                model = g.use(
                    "BlockSparseAttention",
                    model=model,
                    selection="vsa",
                    start_percent=0.2,
                    end_percent=1.0,
                    dense_blocks="",
                    min_tokens=12288,
                    extra_tokens=256,
                    sink_conditioning="exact_kv_and_rows",
                    verbose=False,
                    **{"selection.keep_percent": 10.0},
                )
            common.update(audio_vae=av, ref_image_size="match")
            common.update({f"ref_images.ref_image_{i}": p for i, p in enumerate(pics.values())})
            common.update({f"ref_audios.ref_audio_{i}": a for i, a in enumerate(audio)})
            condition = g.use("MiniMaxH3ReferenceToVideo", **common)
        else:
            for part in ("first", "last"):
                if part in spec:
                    common[part + "_frame"] = pics[spec[part]]
            if "from" in spec:
                common["first_frame"] = g.use("LoadImage", image=job["id"] + "_tail.png")
            condition = g.use("MiniMaxH3ImageToVideo", **common)
        noise = g.use("RandomNoise", noise_seed=spec["seed"])
        guider = g.use("BasicGuider", model=model, conditioning=condition)
        sampler = g.use("KSamplerSelect", sampler_name="euler" if ref and draft else "res_multistep")
        schedule = g.use(
            "BasicScheduler", model=model, scheduler="simple", steps=8 if draft else 20, denoise=1.0
        )
        latent = g.use(
            "SamplerCustomAdvanced",
            noise=noise,
            guider=guider,
            sampler=sampler,
            sigmas=schedule,
            latent_image=[condition[0], 1],
        )
        picture = g.use("VAEDecode", samples=latent, vae=vae)
        sound = g.use("VAEDecodeAudio", samples=latent, vae=av)
        video = g.use("CreateVideo", images=picture, audio=sound, fps=float(FPS))
        g.use("SaveVideo", video=video, filename_prefix=out, format="mp4", **{"format.codec": "auto"})
    verify_graph(g.nodes)
    return g.nodes


def verify_graph(nodes, inventory=None):
    edges = {}
    targets = set()
    for key, node in nodes.items():
        cls = node["class_type"]
        require(cls in _ALLOWED, "NODE", f"非内建节点 {cls}")
        edges[key] = set()
        if cls in ("SaveImage", "SaveVideo"):
            targets.add(key)
        for val in node["inputs"].values():
            if isinstance(val, list):
                require(
                    len(val) == 2 and val[0] in nodes and type(val[1]) is int and val[1] >= 0,
                    "LINK",
                    f"{key} 输入未连接",
                )
                edges[key].add(val[0])
            elif isinstance(val, str) and val.endswith(".safetensors"):
                require(any(val == weight(k) for k in WEIGHTS), "WEIGHT", "模型不在当前锁定清单")
        if inventory is None:
            continue
        require(cls in inventory, "MISSING_NODE", f"ComfyUI 缺少内建节点 {cls}")
        inputs = inventory[cls].get("input", {})
        fields = set(node["inputs"])
        for req, rules in inputs.get("required", {}).items():
            require(
                req in fields or any(f.startswith(req + ".") for f in fields),
                "NODE_SCHEMA",
                f"{cls}.{req} 必填项不兼容",
            )
            choices = rules[0] if isinstance(rules, list) and rules else None
            # File inputs are staged immediately before the individual submission. The
            # initial object_info snapshot cannot enumerate those files in advance.
            if cls in ("LoadAudio", "LoadImage"):
                continue
            if isinstance(choices, list) and req in fields and not isinstance(node["inputs"][req], list):
                require(node["inputs"][req] in choices, "NODE_SCHEMA", f"{cls}.{req} 候选不匹配")
    order = list(graphlib.TopologicalSorter(edges).static_order())
    require(len(targets) == 1 and order[-1] in targets, "OUTPUT", "需要唯一终端输出")
    seen = set(targets)
    for key in reversed(order):
        if key in seen:
            seen.update(edges[key])
    require(seen == set(nodes), "DISCONNECTED", "发现未接入输出的参考素材或推理节点")
    return next(iter(targets))


def requirements(jobs):
    keys = set()
    for job in jobs:
        keys.update(dependencies(graph(job)))
    return {k: WEIGHTS[k] for k in sorted(keys)}
