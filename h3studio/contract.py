"""A small JSON Schema vocabulary shared by runtime validation and editor tooling."""

from __future__ import annotations

import math
import re

from . import SCHEMA
from .util import StudioError, require


def obj(fields, required=()):
    return {
        "type": "object",
        "properties": fields,
        "required": list(required),
        "additionalProperties": False,
    }


def mapping(value):
    return {"type": "object", "additionalProperties": value, "propertyNames": ID}


def arr(items, minimum=0, maximum=10000):
    return {"type": "array", "items": items, "minItems": minimum, "maxItems": maximum}


def enum(*opts):
    return {"type": "string", "enum": list(opts)}


def num(a, b, t="integer"):
    return {"type": t, "minimum": a, "maximum": b}


def txt(end=4096):
    return {"type": "string", "minLength": 1, "maxLength": end, "pattern": r"\S"}


ID = {"type": "string", "pattern": r"^[A-Za-z][A-Za-z0-9_-]{0,47}$"}
BOOL = {"type": "boolean"}
REFS = arr(ID, 0, 9)
ASSET = obj(
    {
        "kind": enum("actor", "location", "prop", "voice", "room", "music", "effect"),
        "name": txt(128),
        "description": txt(),
        "file": txt(512),
        "design": txt(),
        "references": arr(ID, 0, 4),
        "voice": ID,
        "delivery": txt(512),
        "mood": txt(64),
        "rights": txt(512),
        "seed": num(0, 2**53 - 1),
    },
    ("kind", "name"),
)
POSE = obj(
    {
        "zone": txt(100),
        "facing": enum("left", "right", "camera", "away", "neutral"),
        "look": txt(200),
        "holding": arr(ID, 0, 9),
        "action": txt(260),
    },
    ("zone", "facing"),
)
SPEECH = obj(
    {
        "mode": enum("ambience", "native", "voiceover", "mute"),
        "actor": ID,
        "text": txt(600),
        "asset": ID,
        "cue_in": num(0, 3600),
        "cue_out": num(1, 3600),
        "lead": num(0, 240),
        "delivery": txt(512),
        "language": enum("Chinese", "English"),
        "source": enum("recording", "system", "qwen"),
        "voice_name": txt(100),
        "gain_db": num(-30, 12, "number"),
    },
    ("mode",),
)
MARK = obj(
    {
        "x": num(-2, 3, "number"),
        "y": num(-2, 3, "number"),
        "width": num(0.01, 4, "number"),
        "angle": num(-360, 360, "number"),
    },
    ("x", "y", "width"),
)
WAYPOINT = obj({**MARK["properties"], "frame": num(1, 3599)}, ("frame", "x", "y", "width"))
RESPONSE = obj(
    {"follow": ID, "soft": ID, "strong": ID, "threshold_db": num(-65, -12, "number")}, ("follow", "soft")
)
LAYER = obj(
    {
        "asset": ID,
        "start": MARK,
        "end": MARK,
        "path": arr(WAYPOINT, 1, 12),
        "clock": enum("layer", "shot"),
        "in": num(0, 3600),
        "out": num(1, 3600),
        "ease": enum("linear", "smooth"),
        "opacity": num(0, 1, "number"),
        "fade_in": num(0, 3600),
        "fade_out": num(0, 3600),
    },
    ("asset", "start"),
)
COLOR = {"type": "string", "pattern": r"^[0-9a-fA-F]{6}$"}
SHA = {"type": "string", "pattern": r"^[0-9a-f]{64}$"}
ORIGIN = obj(
    {"rights": txt(512), "sha256": SHA, "frames": num(6, 7200 * 24), "analysis": SHA},
    ("rights", "sha256", "frames", "analysis"),
)
EFFECT = obj(
    {
        "shot": ID,
        "asset": ID,
        "at": num(0, 1439),
        "gain_db": num(-60, 12, "number"),
        "in": num(0, 1000000),
        "frames": num(1, 1440),
        "fade_in": num(0, 720),
        "fade_out": num(0, 720),
    },
    ("shot", "asset", "at"),
)
SHOT = obj(
    {
        "id": ID,
        "beat": txt(600),
        "visual": txt(),
        "frames": num(6, 1440),
        "scene": ID,
        "positions": mapping(POSE),
        "end": mapping(POSE),
        "props": REFS,
        "axis": enum("A", "B", "neutral"),
        "bridge": txt(400),
        "size": enum("wide", "medium", "close", "detail"),
        "mode": enum("text", "reference", "continue", "keyframes", "layers"),
        "layers": arr(LAYER, 1, 8),
        "response": RESPONSE,
        "paper": COLOR,
        "source_in": num(0, 7200 * 24 - 1),
        "source_frames": num(6, 1440),
        "quality": enum("draft", "standard"),
        "from": ID,
        "first": ID,
        "last": ID,
        "seed": num(0, 2**53 - 1),
        "speed": num(0.75, 1.35, "number"),
        "trim": num(0, 480),
        "speech": SPEECH,
        "caption": txt(600),
        "sound": txt(800),
        "transition": enum("cut", "dissolve", "black"),
        "overlap": num(0, 240),
        "fade_out": num(0, 240),
        "notes": txt(),
    },
    ("id", "beat", "visual", "frames", "mode", "speech"),
)
CHAPTER = obj(
    {"id": ID, "title": txt(160), "summary": txt(), "shots": arr(SHOT, 1, 240)}, ("id", "title", "shots")
)
TRACK = obj({"asset": ID, "gain_db": num(-60, 6, "number"), "offset": num(0, 500000), "mood": txt(64)})
POLICY = obj(
    {
        "max_gpu_seconds": num(1, 86400),
        "max_project_cu": num(0.001, 10000, "number"),
        "cu_per_hour": num(0.001, 1000, "number"),
        "retries": num(0, 2),
        "max_peak_db": num(-12, 0, "number"),
        "max_spread_lu": num(0, 20, "number"),
        "min_spoken_lufs": num(-60, -15, "number"),
        "max_edit_cps": num(2, 100, "number"),
        "max_shots_per_batch": num(1, 240),
    }
)
FILM = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "H3 Drama Studio 2 film",
    **obj(
        {
            "$schema": txt(256),
            "schema": {"const": SCHEMA},
            "id": ID,
            "title": txt(180),
            "aspect": enum("landscape", "portrait", "square"),
            "resolution": enum("720p", "1080p"),
            "style": txt(1000),
            "concept": txt(32000),
            "language": enum("Chinese", "English"),
            "assets": mapping(ASSET),
            "chapters": arr(CHAPTER, 1, 256),
            "room": TRACK,
            "music": TRACK,
            "effects": arr(EFFECT, 0, 2048),
            "translations": mapping(mapping(txt(600))),
            "origin": ORIGIN,
            "policy": POLICY,
        },
        ("schema", "id", "title", "aspect", "style", "assets", "chapters"),
    ),
}


def check(data, schema=FILM, at="$"):
    if "const" in schema:
        require(
            type(data) is int and data == schema["const"],
            "SCHEMA_VERSION",
            "仅接受 schema=2。旧工程请在独立目录显式转换，避免丢失旁白",
        )
        return
    kind = schema["type"]
    valid = {
        "object": isinstance(data, dict),
        "array": isinstance(data, list),
        "string": isinstance(data, str),
        "integer": type(data) is int,
        "boolean": type(data) is bool,
        "number": type(data) in (int, float),
    }[kind]
    if not valid:
        raise StudioError("TYPE", f"{at} 需要 {kind}")
    if kind == "object":
        for k in schema.get("required", []):
            require(k in data, "REQUIRED", f"{at} 缺少 {k}")
        for k, v in data.items():
            if "propertyNames" in schema:
                check(k, schema["propertyNames"], at + ".key")
            sub = schema.get("properties", {}).get(k, schema["additionalProperties"])
            require(sub, "UNKNOWN_FIELD", f"不支持 {at}.{k}，请检查拼写或输入版本")
            check(v, sub, f"{at}.{k}")
    if kind == "array":
        require(schema["minItems"] <= len(data) <= schema["maxItems"], "COUNT", f"{at} 数量超出允许范围")
        for i, v in enumerate(data):
            check(v, schema["items"], f"{at}[{i}]")
    if kind == "string":
        require(
            not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", data),
            "TEXT",
            f"{at} 不允许控制字符",
        )
        require(
            schema.get("minLength", 0) <= len(data) <= schema.get("maxLength", 32000),
            "LENGTH",
            f"{at} 长度无效",
        )
        if "pattern" in schema:
            require(re.search(schema["pattern"], data), "FORMAT", f"{at} 格式无效")
        if "enum" in schema:
            require(data in schema["enum"], "OPTION", f"{at} 请使用 {schema['enum']}")
    if kind in ("integer", "number"):
        require(
            schema["minimum"] <= data <= schema["maximum"] and math.isfinite(data),
            "RANGE",
            f"{at} 需在 {schema['minimum']} 到 {schema['maximum']} 之间",
        )
