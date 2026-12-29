"""The creative contract. No I/O during prompt compilation, no implicit model fallbacks."""

from __future__ import annotations

import copy
import math
import re
from fractions import Fraction
from pathlib import Path

from . import FPS
from .contract import check
from .util import clean_id, digest, fingerprint, inside, read_json, require

LIMITS = {
    "max_gpu_seconds": 1800,
    "retries": 2,
    "max_peak_db": -0.5,
    "max_spread_lu": 5.0,
    "min_spoken_lufs": -42.0,
    "max_edit_cps": 8.0,
    "max_shots_per_batch": 32,
}
PICTURES = {"actor", "location", "prop"}
ASPECTS = {"landscape": (1344, 768), "portrait": (768, 1344), "square": (1024, 1024)}
CANVAS = {
    "720p": {"landscape": (1280, 720), "portrait": (720, 1280), "square": (720, 720)},
    "1080p": {"landscape": (1920, 1080), "portrait": (1080, 1920), "square": (1080, 1080)},
}
SPOKEN = {"voiceover", "native"}
TAGS = re.compile(r"<\s*/?\s*(?:d\b|(?:Subject|Picture|Setting|Audio|Video)\b)", re.I)


def source_index(shot, frame):
    """Source displayed on output frame n. Never select a frame after its intended instant."""
    return shot.get("trim", 0) + int(Fraction(str(shot.get("speed", 1))) * frame)


def source_end(shot):
    return shot.get("trim", 0) + math.ceil(Fraction(str(shot.get("speed", 1))) * shot["frames"])


def raw_frames(shot):
    """Round UP to the H3 grid so edit handles and the entire cut are available."""
    needed = source_end(shot)
    return 5 + 17 * max(0, -((5 - needed) // 17))


def ordered_actors(shot):
    return sorted(shot.get("positions", {}))


def visual_refs(shot):
    if shot["mode"] == "layers":
        return list(dict.fromkeys(k["asset"] for k in shot["layers"]))
    if shot["mode"] == "keyframes":
        return list(dict.fromkeys(shot[k] for k in ("first", "last") if k in shot))
    if shot["mode"] != "reference":
        return []
    return ordered_actors(shot) + ([shot["scene"]] if "scene" in shot else []) + shot.get("props", [])


def camera_refs(shot, assets):
    refs = visual_refs(shot)
    speech = shot["speech"]
    if speech["mode"] == "native":
        voice = assets[speech["actor"]].get("voice")
        if voice:
            refs.append(voice)
    return refs


def normalize_line(text):
    return " ".join(text.split())


def prompt(film, shot) -> str:
    """Generate role bindings from identities, never from the order of speaking."""
    assets = film["assets"]
    actors = ordered_actors(shot)
    speech = shot["speech"]
    is_ref = shot["mode"] == "reference"
    style = normalize_line(film["style"])
    visual = f"[Shot 1] {style}. {shot.get('size', 'medium')} shot. {normalize_line(shot['visual'])}"
    visual += " One continuous take."
    defs = []
    retention = []
    loc = shot.get("scene")
    if not is_ref and loc and assets[loc].get("description"):
        visual += f" Setting: {normalize_line(assets[loc]['description'])}."
    if shot.get("bridge"):
        visual += f" Spatial transition: {normalize_line(shot['bridge'])}."
    for n, key in enumerate(visual_refs(shot), 1):
        asset = assets[key]
        desc = asset.get("description", asset["name"])
        role = (
            f"<Subject {actors.index(key) + 1}>"
            if key in actors
            else ("<Setting 1>" if key == loc else asset["name"])
        )
        defs.append(f"{role} is {normalize_line(desc)} in <Picture {n}>.")
        retention.append(f"{role}: fully_preserved from <Picture {n}>.")
    for n, key in enumerate(actors, 1):
        pos = shot["positions"][key]
        role = f"<Subject {n}>" if is_ref else assets[key].get("description", assets[key]["name"])
        held = ", ".join(assets[p]["name"] for p in pos.get("holding", []))
        visual += f" {role} starts at {pos['zone']}, facing {pos['facing']}"
        if held:
            visual += f", holding {held}"
        visual += "."
        if pos.get("look"):
            visual += f" Appearance: {pos['look']}."
        if pos.get("action"):
            visual += f" {pos['action']}."
        if key in shot.get("end", {}):
            after = shot["end"][key]
            visual += f" Ends at {after['zone']}, facing {after['facing']}."
            if after.get("look"):
                visual += f" Final appearance: {normalize_line(after['look'])}."
            if after.get("action"):
                visual += f" {normalize_line(after['action'])}."
            if held or "holding" in after:
                last_held = ", ".join(assets[p]["name"] for p in after.get("holding", []))
                visual += f" Finally holding {last_held}." if last_held else " Hands now empty."
    sound = shot.get("sound", "Subtle natural ambience and realistic synchronized foley.")
    if speech["mode"] == "native":
        actor = assets[speech["actor"]]
        role = f"<Subject {actors.index(speech['actor']) + 1}>" if is_ref else actor["name"]
        if actor.get("voice"):
            defs.append(f"<Audio 1> is the voice timbre for {role} (S1).")
            retention.append(f"<Audio 1>: reference for {role}'s voice only.")
        accent = speech.get("delivery", actor.get("delivery", "naturally"))
        lang = speech.get("language", film.get("language", "Chinese"))
        visual += f" {role} (S1) speaks {accent}, with natural lip sync: <d>[{lang}] {normalize_line(speech['text'])}</d>"
    elif speech["mode"] == "mute":
        sound = "N/A"
    else:
        sound += " No spoken dialogue or singing."
    if is_ref:
        sections = [
            "subject_definitions:\n" + "\n".join(defs),
            "summary:\n" + normalize_line(shot["beat"]),
            "retention_analysis:\n" + "\n".join(retention),
            "detailed_description:\n" + visual,
        ]
    else:
        sections = []
        start = shot["mode"] == "continue" or "first" in shot
        final = "last" in shot
        uses = []
        if start:
            uses.append("at 0.00 seconds, <Picture 1> is fully referenced")
        if final:
            uses.append(f"at the final frame, <Picture {2 if start else 1}> is fully referenced")
        if uses:
            sections.append("For the target video, " + ", and ".join(uses) + ".")
        sections.append("integrated_multimodal_description: " + visual)
    return "\n\n".join(
        [*sections, "overall_soundscape: " + normalize_line(sound), "non_diegetic_music: N/A"]
    )


def _untagged(x, where):
    if isinstance(x, str):
        require(not TAGS.search(x), "RAW_TAG", f"{where} 请用素材 ID 和对白字段，模型标签将自动生成")
    elif isinstance(x, dict):
        for k, v in x.items():
            if k not in {"file", "rights", "notes", "concept", "$schema"}:
                _untagged(v, where + "." + k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            _untagged(v, where + f"[{i}]")


def duration(shots):
    return sum(s["frames"] for s in shots) - sum(s.get("overlap", 0) for s in shots[:-1])


def frames_to_time(frames):
    t = round(frames * 1000 / FPS)
    h, t = divmod(t, 3600000)
    m, t = divmod(t, 60000)
    s, ms = divmod(t, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class Film:
    def __init__(self, data, root: Path):
        check(data)
        _untagged(data, data["id"])
        self.root = root.resolve()
        self.data = copy.deepcopy(data)
        self.id = clean_id(data["id"])
        self.revision = fingerprint(data)
        self.policy = LIMITS | self.data.get("policy", {})
        require(
            ("cu_per_hour" in self.policy) == ("max_project_cu" in self.policy),
            "BUDGET",
            "cu_per_hour 和 max_project_cu 必须一起提供",
        )
        self.assets = self.data["assets"]
        self.chapters = {}
        self.shots = {}
        self.parents = {}
        self.warnings = []
        self.tracks = {}
        self._ids = set()
        self.generated = []
        self._validate_assets()
        self._validate_story()
        self.frames = duration(list(self.shots.values()))
        self._validate_post()

    def _validate_post(self):
        for e in self.data.get("effects", []):
            k = e["shot"]
            self.reference(e["asset"], {"effect"}, k)
            require(
                k in self.shots and e["at"] < self.shots[k]["frames"], "EFFECT_TIME", f"{k} 音效起点越界"
            )
            if "frames" in e:
                require(
                    e.get("fade_in", 0) + e.get("fade_out", 0) <= e["frames"],
                    "EFFECT_TIME",
                    f"{k} 音效淡变比素材长",
                )
        tracks = self.data.get("translations", {})
        require(
            len(tracks) <= 12 and len({k.casefold() for k in tracks}) == len(tracks),
            "LANGUAGE",
            "需要最多 12 条不同的语言轨",
        )
        captions = {k for k, s in self.shots.items() if s.get("caption", s["speech"].get("text"))}
        for language, text in tracks.items():
            clean_id(language)
            require(
                re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language)
                and language.lower() != "original",
                "LANGUAGE",
                "语言标识例如 en、zh-Hans 或 en-GB",
            )
            require(
                captions and set(text) == captions,
                "TRANSLATION",
                f"{language} 字幕需逐一对应全部有字幕的镜头",
                missing=sorted(captions - set(text)),
                extra=sorted(set(text) - captions),
            )

    @classmethod
    def load(cls, root):
        root = Path(root).resolve()
        return cls(read_json(inside(root, "film.json")), root)

    def _unique(self, key):
        clean_id(key)
        require(
            key.lower() not in self._ids,
            "DUPLICATE_ID",
            f"镜头、章节、素材 ID 必须唯一（忽略大小写） {key}",
        )
        self._ids.add(key.lower())

    def reference(self, key, kinds, where):
        require(
            key in self.assets and self.assets[key]["kind"] in kinds,
            "BAD_REF",
            f"{where} 引用 {key} 无效，要求 {sorted(kinds)}",
        )
        return self.assets[key]

    def media(self, key):
        item = self.assets[key]
        require("file" in item, "NO_FILE", f"{key} 需要先生成素材")
        p = inside(self.root, item["file"])
        require(
            p.is_file() and p.stat().st_size > 0, "MISSING_ASSET", f"缺少或空素材 {key} ({item['file']})"
        )
        return p

    def inventory(self):
        result = {}
        for k, item in self.assets.items():
            if "file" in item:
                p = self.media(k)
                result[k] = {"sha256": digest(p), "bytes": p.stat().st_size}
        return result

    def _validate_assets(self):
        images = {".jpg", ".jpeg", ".png", ".webp"}
        sound = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg"}
        for k, a in self.assets.items():
            self._unique(k)
            pic = a["kind"] in PICTURES
            require(("file" in a) != ("design" in a), "ASSET_SOURCE", f"{k} 需要 file 或 design，二选一")
            if "file" in a:
                p = inside(self.root, a["file"])
                require(
                    a["file"].startswith("assets/") and p.suffix.lower() in (images if pic else sound),
                    "ASSET_PATH",
                    f"{k} 请放入 assets/ 下并使用匹配的图片或音频文件",
                )
                require(not a.get("references"), "ASSET_SOURCE", f"{k} 文件素材不能带设计参考图")
                require("rights" in a, "RIGHTS", f"{k} 请记录素材来源和使用授权")
            else:
                require(pic, "ASSET_SOURCE", f"{k} 音频应提供授权文件")
            if "voice" in a:
                require(a["kind"] == "actor", "VOICE", f"{k} 只有角色能指定声音")
                self.reference(a["voice"], {"voice"}, k)
            require(
                len(set(a.get("references", []))) == len(a.get("references", [])),
                "DUPLICATE_REF",
                f"{k} 设计参考图重复",
            )
            for r in a.get("references", []):
                self.reference(r, PICTURES, k)

        # Topological order even if a reference was declared later.
        def visit(key, stack):
            if key in self.parents or "file" in self.assets[key]:
                return
            require(
                key not in stack and len(stack) < 32, "ASSET_CYCLE", f"{key} 设计参考成环或超过 32 层"
            )
            refs = self.assets[key].get("references", [])
            for r in refs:
                visit(r, stack + [key])
            self.parents[key] = [r for r in refs if "design" in self.assets[r]]
            self.generated.append(key)

        for key in sorted(self.assets):
            visit(key, [])
        for kind in ("room", "music"):
            track = self.data.get(kind)
            if track:
                require(("asset" in track) != ("mood" in track), "TRACK", f"{kind} 应指定 asset 或 mood")
                if "asset" in track:
                    key = track["asset"]
                else:
                    matches = sorted(
                        k
                        for k, a in self.assets.items()
                        if a["kind"] == kind and a.get("mood") == track["mood"]
                    )
                    require(matches, "NO_TRACK", f"找不到符合 {track['mood']} 的授权 {kind} 素材")
                    key = matches[0]
                self.reference(key, {kind}, kind)
                self.tracks[kind] = track | {"asset": key}

    def _validate_story(self):
        prior = None
        last_pose = {}
        for chapter in self.data["chapters"]:
            ch = chapter["id"]
            self._unique(ch)
            self.chapters[ch] = []
            for s in chapter["shots"]:
                key = s["id"]
                self._unique(key)
                self._validate_shot(s, prior)
                scene = s.get("scene")
                if prior and scene and scene == prior.get("scene") and not s.get("bridge"):
                    axis = s.get("axis", "neutral")
                    prev = prior.get("axis", "neutral")
                    require(
                        axis == prev or "neutral" in (axis, prev), "AXIS", f"{key} 跨轴，需补充 bridge"
                    )
                for k, p in s.get("positions", {}).items():
                    if scene and (scene, k) in last_pose and not s.get("bridge"):
                        old = last_pose[scene, k]
                        changed = [
                            a for a in ("zone", "facing", "look", "holding") if old.get(a) != p.get(a)
                        ]
                        require(
                            not changed,
                            "CONTINUITY",
                            f"{key} 的 {k} 状态改变 {changed}，请补充前镜 end 或本镜 bridge",
                        )
                    last_pose[scene, k] = s.get("end", {}).get(k, p)
                self.chapters[ch].append(key)
                self.shots[key] = s
                prior = s
            require(not prior.get("overlap"), "END_TRANSITION", f"{ch} 章节末镜请使用 fade_out")
        for group in self.chapters.values():
            for i, key in enumerate(group):
                item = self.shots[key]
                require(
                    not item.get("fade_out") or i == len(group) - 1,
                    "END_TRANSITION",
                    f"{key} fade_out 仅用于末镜",
                )

    def _validate_shot(self, s, prior):
        key = s["id"]
        mode = s["mode"]
        if "source_in" in s or "source_frames" in s:
            require(
                "origin" in self.data
                and "source_in" in s
                and "source_frames" in s
                and mode == "text"
                and source_end(s) <= s["source_frames"]
                and s["source_in"] + s["source_frames"] <= self.data["origin"]["frames"],
                "SOURCE_RANGE",
                f"{key} 超过所导入原片范围",
            )
        require(
            (mode == "layers") == ("layers" in s) and (mode == "layers" or "paper" not in s),
            "LAYER_MODE",
            f"{key} 图层参数只用于 layers 模式",
        )
        if response := s.get("response"):
            anchors = [item for item in s.get("layers", []) if item["asset"] == response["follow"]]
            require(
                mode == "layers"
                and s["speech"]["mode"] == "voiceover"
                and not s.get("trim")
                and s.get("speed", 1) == 1
                and len(anchors) == 1,
                "RESPONSE",
                "声音动作层需要正常速度、无入点裁剪、单一跟随图层和独立配音",
            )
            anchor = anchors[0]
            require(
                not set(anchor).intersection(("fade_in", "fade_out", "in", "out"))
                and anchor.get("opacity", 1) == 1,
                "RESPONSE",
                "声音动作层需要跟随整镜可见的不透明度 100% 图层",
            )
            for version in ("soft", "strong"):
                if version in response:
                    item = self.reference(response[version], PICTURES, key)
                    require(
                        item.get("file", "").lower().endswith(".png"),
                        "RESPONSE",
                        "动作状态请使用与跟随图层同尺寸的透明 PNG",
                    )
        if mode == "layers":
            require(
                not {"scene", "positions", "end", "props"} & s.keys()
                and s["speech"]["mode"] in ("mute", "voiceover"),
                "LAYER_MODE",
                f"{key} 使用图层坐标和独立配音或静音",
            )
            require(
                re.fullmatch(r"[0-9a-fA-F]{6}", s.get("paper", "152C34")),
                "LAYER_COLOR",
                "画布颜色需为六位十六进制",
            )
            for layer in s["layers"]:
                asset = self.reference(layer["asset"], PICTURES, key)
                require("file" in asset, "LAYER_SOURCE", "图层需引用已授权的本机图片")
                lo = layer.get("in", 0)
                hi = layer.get("out", source_end(s))
                require(
                    lo < hi <= source_end(s)
                    and layer.get("fade_in", 0) + layer.get("fade_out", 0) <= hi - lo,
                    "LAYER_TIME",
                    f"{key} 图层出入点或淡变区间无效",
                )
                if "path" in layer:
                    start, stop = (0, source_end(s)) if layer.get("clock") == "shot" else (lo, hi)
                    ticks = [start, *(p["frame"] for p in layer["path"]), stop - 1]
                    require(
                        "end" in layer and sorted(set(ticks)) == ticks,
                        "LAYER_PATH",
                        f"{key} 中间关键帧必须严格递增、在首尾帧之间并有 end",
                    )
        scene = s.get("scene")
        if scene:
            self.reference(scene, {"location"}, key)
        for k in s.get("props", []):
            self.reference(k, {"prop"}, key)
        actors = ordered_actors(s)
        for k in actors:
            self.reference(k, {"actor"}, key)
        for role in ("positions", "end"):
            for k, p in s.get(role, {}).items():
                require(k in actors, "POSE", f"{key} 结束角色 {k} 无开场站位")
                for a in p.get("holding", []):
                    self.reference(a, {"prop"}, key)
        require(mode == "reference" or not s.get("props"), "MODE", f"{key} 道具图片输入仅支持 reference")
        require(mode != "text" or not (scene or actors), "MODE", f"{key} 携带锚点请选 reference")
        require(("from" in s) == (mode == "continue"), "CONTINUE", f"{key} continue 需要且独占 from")
        if mode == "continue":
            require(prior and prior["id"] == s["from"], "CONTINUE", f"{key} 必须续接紧邻的前一个镜头")
            require(
                not prior.get("overlap") and not prior.get("fade_out"),
                "CONTINUE",
                f"{key} 续拍必须从未叠化或淡黑的剪切点衔接",
            )
        require(
            (mode == "keyframes") == bool(s.get("first") or s.get("last")),
            "KEYFRAMES",
            f"{key} 首尾帧模式无效",
        )
        for pos in ("first", "last"):
            if pos in s:
                self.reference(s[pos], PICTURES, key)
        pics = visual_refs(s)
        require(
            len(pics) == len(set(pics)) <= 9 and (mode != "reference" or pics),
            "REF_LIMIT",
            f"{key} reference 需要 1 至 9 个不重复图像",
        )
        require(raw_frames(s) <= 3600, "LENGTH", f"{key} 原片超过 3600 帧")
        if mode != "layers" and "source_in" not in s and (raw_frames(s) > 362 or raw_frames(s) < 124):
            self.warnings.append(f"{key} 原片 {raw_frames(s)} 帧，超出常见 5–15 秒工作区间，需试镜")
        tr = s.get("transition", "cut")
        n = s.get("overlap", 0)
        enter = prior.get("overlap", 0) if prior else 0
        require(
            (tr == "cut") == (n == 0) and n + enter + s.get("fade_out", 0) < s["frames"],
            "TRANSITION",
            f"{key} 转场长度无效，cut 需要 0 帧，其他转场需要正数且不能占满镜头",
        )
        v = s["speech"]
        m = v["mode"]
        if m in SPOKEN:
            require("text" in v, "DIALOGUE", f"{key} 缺台词")
            start = v.get("cue_in", 0)
            stop = v.get("cue_out", s["frames"] - n - s.get("fade_out", 0))
            require(
                0 <= start < stop <= s["frames"] - n - s.get("fade_out", 0),
                "CUE_RANGE",
                f"{key} 对白时间越界",
            )
            lang = v.get("language", self.data.get("language", "Chinese"))
            if lang == "Chinese":
                count = len(re.findall(r"[\u4e00-\u9fff]", v["text"]))
                require(
                    count * FPS <= self.policy["max_edit_cps"] * (stop - start),
                    "PACE",
                    f"{key} 台词过长，缩短或拆镜",
                )
            if "actor" in v:
                self.reference(v["actor"], {"actor"}, key)
            if m == "native":
                require(
                    v.get("actor") in actors
                    and not {"asset", "source", "voice_name", "lead", "gain_db"} & v.keys(),
                    "NATIVE",
                    f"{key} 原生开口要有出镜角色，禁用外部配音参数",
                )
                require(
                    not self.assets[v["actor"]].get("voice") or mode == "reference",
                    "VOICE",
                    f"{key} 锁声纹需要 reference 模式",
                )
                require(s.get("speed", 1) == 1, "NATIVE", f"{key} 原生对白镜不能变速")
            else:
                source = v.get("source", "recording")
                if source == "recording":
                    self.reference(v.get("asset"), {"voice"}, key)
                    require("voice_name" not in v, "VOICE", f"{key} 独立录音不能同时指定合成声线")
                else:
                    require(not v.get("asset"), "VOICE", f"{key} 已指定合成，请移除录音")
                    if source == "qwen":
                        require(v.get("voice_name"), "VOICE", f"{key} 请指定本地 CustomVoice 预置声线")
                require(not v.get("lead") or prior, "LEAD", f"{key} 首镜不能抢跑")
        else:
            require(set(v) == {"mode"}, "DIALOGUE", f"{key} 无对白镜包含台词或配音设置")
        if mode not in ("reference", "text", "layers") and not scene and not s.get("bridge"):
            self.warnings.append(f"{key} 未标注叙事场景，需复查空间连续性")
        refs = camera_refs(s, self.assets)
        self.parents[key] = [k for k in refs if k in self.generated]
        if mode == "continue":
            self.parents[key].append(s["from"])

    def node(self, key):
        return self.shots[key] if key in self.shots else self.assets[key]

    def refs(self, key):
        if key in self.shots:
            return camera_refs(self.shots[key], self.assets)
        return self.assets[key].get("references", [])

    def compiled(self, key) -> dict:
        """Only facts that can change raw pixels or generated sound belong in this key."""
        a = self.node(key)
        if a.get("mode") == "layers":
            return {
                "type": "video",
                "mode": "layers",
                "aspect": self.data["aspect"],
                **({"resolution": self.data["resolution"]} if "resolution" in self.data else {}),
                "length": source_end(a),
                "layers": a["layers"],
                "paper": a.get("paper", "152C34"),
                "mute": True,
                "refs": self.refs(key),
                "seed": a.get("seed", 0),
            }
        if key in self.assets:
            info = {
                "type": "image",
                "text": normalize_line(a["design"]) + " " + self.data["style"],
                "refs": self.refs(key),
            }
        else:
            info = {
                "type": "video",
                "mode": a["mode"],
                "quality": a.get("quality", "standard"),
                "aspect": self.data["aspect"],
                "text": prompt(self.data, a),
                "length": raw_frames(a),
                "mute": a["speech"]["mode"] == "mute",
                "refs": self.refs(key),
                "voice_ref": a["speech"]["mode"] == "native"
                and bool(self.assets[a["speech"]["actor"]].get("voice")),
            }
            for attr in ("first", "last", "from"):
                if attr in a:
                    info[attr] = a[attr]
            if "from" in a:
                prev = self.shots[a["from"]]
                info["tail_index"] = source_index(prev, prev["frames"] - 1)
        info["seed"] = a.get("seed", int(fingerprint([self.id, key])[:12], 16))
        return info

    def scope(self, chapter=None):
        if chapter is None:
            return list(self.shots)
        require(chapter in self.chapters, "CHAPTER", f"未知章 {chapter}")
        return list(self.chapters[chapter])

    def affected(self, keys):
        hits = set(keys)
        affected = []
        for k, parents in self.parents.items():
            if k not in hits and hits.intersection(parents):
                hits.add(k)
                affected.append(k)
        return affected

    def canvas(self, sim=False, *, layer=False):
        from .previz import SIZES

        profile = self.data.get("resolution")
        aspect = self.data["aspect"]
        if profile and (not sim or layer or all(s["mode"] == "layers" for s in self.shots.values())):
            return CANVAS[profile][aspect]
        return (SIZES if sim else ASPECTS)[aspect]

    def summary(self):
        return {
            "id": self.id,
            "revision": self.revision,
            "title": self.data["title"],
            **({"resolution": self.data["resolution"]} if "resolution" in self.data else {}),
            "chapters": len(self.chapters),
            "shots": len(self.shots),
            "assets": len(self.assets),
            "frames": self.frames,
            "seconds": round(self.frames / FPS, 3),
            "warnings": self.warnings,
        }
