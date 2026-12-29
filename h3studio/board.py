"""An offline, read-only screening room. No server, CDN, paths outside the project, or silent writes."""

from __future__ import annotations

import base64
import hashlib
import importlib.resources
import zipfile
from copy import deepcopy
from pathlib import Path
from urllib.parse import quote

from . import FPS, __version__
from .edit import verify_cut
from .plan import Planner
from .util import canonical, digest, fingerprint, inside, put_text, read_json, require, staged_file


def _url(path):
    return "../" + quote(path, safe="/_-.")


def _data(db, backend):
    f = db.film
    plan = Planner(db, backend)
    states = plan.inspect()
    records = db.rows(
        "SELECT id FROM exports WHERE backend=? AND revision=? ORDER BY rowid DESC",
        (backend, f.revision),
    )
    cut = None
    timeline = {}
    if all(states[k] == "CURRENT" for k in f.shots):
        for record in records:
            r = db.export(record["id"])
            if (
                r["chapter"]
                or not all(plan.heads.get(k) == t for k, t in r["takes"].items())
                or not db.post_current(r)
            ):
                continue
            _, folder = verify_cut(db, r["id"])
            edl = read_json(folder / "timeline.json")
            timeline = {e["shot"]: e for e in edl["clips"]}
            cut = {
                **r,
                "media": _url(r["folder"] + "/film.mp4"),
                "qc": read_json(folder / "qc.json"),
                "captions": edl.get("captions", []),
                "burned": edl.get("burned", True),
            }
            break
    groups = {}
    for row in db.rows("SELECT * FROM tasks WHERE backend=? ORDER BY rowid DESC", (backend,)):
        if row["state"] != "READY":
            continue
        unit = row["unit"]
        if unit not in states:
            continue
        item = db.task(row["id"])
        preview = item["report"].get("sheet")
        if not db.verified_path(item):
            continue
        groups.setdefault(unit, []).append(
            {
                "id": row["id"],
                "selected": row["id"] == plan.heads.get(unit),
                "number": item["spec"].get("take_number", item["spec"]["variation"] + 1),
                "seconds": row["cost"],
                "seed": item["spec"]["camera"]["seed"],
                "file": _url(row["path"]),
                "sheet": _url(preview) if preview else None,
            }
        )
    shots = []
    cursor = 0
    for n, c in enumerate(f.data["chapters"]):
        for s in c["shots"]:
            k = s["id"]
            entry = timeline.get(k)
            cursor = entry["start"] if entry else cursor
            line = s.get("caption", s["speech"].get("text", ""))
            lines = {"original": line} if line else {}
            lines.update({lang: t[k] for lang, t in f.data.get("translations", {}).items() if k in t})
            shots.append(
                {
                    "id": k,
                    "chapter": n + 1,
                    "title": c["title"],
                    "start": cursor,
                    "end": cursor + s["frames"],
                    "beat": s["beat"],
                    "size": s.get("size", "medium"),
                    "visual": s["visual"],
                    "mode": s["mode"],
                    "takes": groups.get(k, []),
                    "line": lines.get((cut or {}).get("subtitle_lang", "original"), ""),
                    "lines": lines,
                    "state": states[k],
                    "affected": f.affected([k]),
                    "transition": s.get("transition", "cut"),
                }
            )
            cursor += s["frames"] - s.get("overlap", 0)
    assets = []
    for k, item in f.assets.items():
        if item["kind"] not in ("actor", "location", "prop"):
            continue
        picks = [t for t in groups.get(k, []) if t["selected"]]
        assets.append(
            {
                "id": k,
                "kind": item["kind"],
                "name": item["name"],
                "desc": item.get("description", ""),
                "src": picks[0]["file"] if picks else _url(item["file"]) if item.get("file") else None,
            }
        )
    return {
        "id": f.id,
        "title": f.data["title"],
        "fps": FPS,
        "revision": f.revision,
        "version": __version__,
        "backend": backend,
        "cut": cut,
        "shots": shots,
        "assets": assets,
        "frames": f.frames,
        "chapters": len(f.chapters),
        "warnings": f.warnings,
    }


def _html(data):
    root = importlib.resources.files("h3studio").joinpath("resources")

    def template(name):
        return root.joinpath("screen." + name).read_text("utf-8")

    js = template("js")
    script_hash = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    text = template("html").replace("__CSS__", template("css")).replace("__SCRIPT_HASH__", script_hash)
    text = text.replace("__JS__", js).replace(
        "__DATA__", canonical(data).decode().replace("<", r"\u003c")
    )
    return text


def review_page(db, backend):
    data = _data(db, backend)
    text = _html(data)
    page = inside(db.root, f"review/{backend}.html")
    require(
        not page.exists()
        or page.read_text("utf-8").startswith("<!doctype html>\n<!-- H3 GENERATED -->"),
        "EXISTS",
        "审片页位置已有其他文件",
    )
    put_text(page, text, replace=True)
    return {
        "file": str(page),
        "cut": data["cut"]["id"] if data["cut"] else None,
        "revision": db.film.revision,
    }


def _screen_data(data):
    """Use a positive allowlist. No raw takes, prompts, names of local files, or prior notes."""
    cut = data["cut"]
    require(cut, "NO_CUT", "请先为当前选用镜头导出完整剪辑")
    names = [k for k in ("film.mp4", "captions.srt") if k in cut["files"]]
    qc = cut["qc"]
    safe_qc = {k: qc[k] for k in ("issues", "verdict", "levels", "media")}
    if "waveform" in qc:
        safe_qc["waveform"] = {k: qc["waveform"][k] for k in ("sample_rate", "samples_per_bin", "peaks")}
    if "picture" in qc:
        safe_qc["picture"] = {
            "events": qc["picture"]["events"],
            "observations": qc["picture"].get("observations", []),
        }
    safe_qc["voice_windows"] = [
        {k: r[k] for k in ("shot", "frame", "end", "detected_energy")}
        for r in qc.get("voice_windows", [])
        if not r["detected_energy"]
    ]
    compact = {
        k: data[k]
        for k in ("title", "id", "revision", "backend", "fps", "frames", "version", "chapters")
    }
    compact.update(
        screening=True,
        assets=[],
        warnings=[],
        shots=[],
        cut={
            "id": cut["id"],
            "state": cut["state"],
            "subtitle_lang": cut.get("subtitle_lang", "original"),
            "burned": cut["burned"],
            "captions": [{k: c[k] for k in ("start", "end", "text")} for c in cut["captions"]],
            "media": "film.mp4",
            "files": {k: cut["files"][k] for k in names},
            "qc": safe_qc,
        },
    )
    for s in data["shots"]:
        item = {k: s[k] for k in ("id", "start", "end", "chapter", "state")}
        item.update(
            beat="对白与字幕" if s["line"] else "画面与调度",
            line=s["line"],
            lines={cut.get("subtitle_lang", "original"): s["line"]} if s["line"] else {},
            title="审片副本",
            takes=[],
            selection=cut["takes"][s["id"]],
        )
        compact["shots"].append(item)
    return compact


def screening(db, backend, destination):
    require(destination.suffix.lower() == ".zip", "FORMAT", "独立审片包需要 .zip 文件名")
    require(not destination.resolve().is_relative_to(db.root), "SCREENING", "请把审片包保存到影片工程外")
    data = _data(db, backend)
    compact = _screen_data(data)
    folder = inside(db.root, data["cut"]["folder"])
    html = _html(compact).encode("utf-8")
    hashes = {"index.html": hashlib.sha256(html).hexdigest(), **compact["cut"]["files"]}
    with staged_file(destination) as tmp:
        with zipfile.ZipFile(tmp, "w", allowZip64=True) as z:
            z.writestr("index.html", html, compress_type=zipfile.ZIP_DEFLATED)
            for name in compact["cut"]["files"]:
                z.write(inside(folder, name), name)
        with zipfile.ZipFile(tmp) as z:
            for name, expected in hashes.items():
                with z.open(name) as src:
                    require(
                        hashlib.file_digest(src, "sha256").hexdigest() == expected,
                        "CHANGED",
                        "打包期间文件已变化",
                    )
    return {
        "file": str(destination),
        "sha256": digest(destination),
        "cut": compact["cut"]["id"],
        "state": compact["cut"]["state"],
        "files": list(hashes),
        "includes_raw": False,
        "sent": False,
    }


def _review(db, path: Path):
    data = read_json(path)
    require(
        isinstance(data, dict)
        and data.get("format") == "h3-review-1"
        and data.get("revision") == db.film.revision
        and data.get("project") == db.film.id,
        "STALE",
        "审片记录对应其他剧本",
    )
    backend = data.get("backend")
    planner = Planner(db, backend)
    current = _data(db, backend)
    require(
        "cut" in data and data["cut"] == (current["cut"]["id"] if current["cut"] else None),
        "STALE",
        "剪辑已变更，请核实审片记录",
    )
    result = []
    require(isinstance(data.get("items"), list), "NOTES", "审片意见需要列表")
    for item in data["items"]:
        require(isinstance(item, dict), "NOTES", "审片意见格式错误")
        k = item.get("shot")
        text = item.get("note", "")
        changes = item.get("captions", {})
        require(
            isinstance(k, str)
            and k in db.film.shots
            and isinstance(text, str)
            and len(text) <= 1000
            and isinstance(changes, dict)
            and (text.strip() or changes),
            "NOTES",
            "镜号或意见无效",
        )
        require(item.get("take") == planner.heads.get(k), "STALE", "选用镜头已经变更")
        shot = db.film.shots[k]
        for lang, value in changes.items():
            require(
                shot.get("caption", shot["speech"].get("text"))
                and (lang == "original" or lang in db.film.data.get("translations", {}))
                and isinstance(value, str)
                and value.strip()
                and len(value) <= 600
                and "\x00" not in value,
                "CAPTION_CHANGE",
                f"{k} 仅能建议替换现有字幕",
            )
        result.append(
            {
                "shot": k,
                "note": text,
                **({"captions": changes} if changes else {}),
                "take": item.get("take"),
                "dependency_check": db.film.affected([k]),
            }
        )
    require(result and len({i["shot"] for i in result}) == len(result), "NOTES", "需要不重复的非空意见")
    return data, result


def notes(db, path: Path):
    data, result = _review(db, path)
    with db.db:
        db.event("editor_notes", {"cut": data["cut"], "backend": data["backend"], "items": result})
    return {"items": result, "submitted": 0}


def feedback(db, path, approve=None):
    """Only typed subtitle suggestions can become a new revision, never instructions in prose."""
    from .film import Film
    from .project import revise

    data, items = _review(db, path)
    f = db.film
    manifest = deepcopy(f.data)
    shots = {s["id"]: s for ch in manifest["chapters"] for s in ch["shots"]}
    changes = []
    for item in items:
        key = item["shot"]
        shot = shots[key]
        for lang, value in item.get("captions", {}).items():
            value = value.strip()
            if lang == "original":
                old = shot.get("caption", shot["speech"].get("text"))
                if old != value:
                    shot["caption"] = value
            else:
                text = manifest["translations"][lang]
                old = text[key]
                text[key] = value
            if old != value:
                changes.append({"shot": key, "lang": lang, "before": old, "after": value})
    require(changes, "NO_CHANGES", "没有可替换的字幕，文字意见可用 notes 记录")
    target = Film(manifest, db.root)
    require(
        all(f.compiled(k) == target.compiled(k) for k in f.parents),
        "FEEDBACK",
        "仅允许替换字幕，不能改变拍摄参数",
    )
    token = fingerprint({"review": data, "target": target.revision})
    result = {
        "state": "PROPOSED",
        "digest": token,
        "changes": changes,
        "submitted": 0,
        "revision": f.revision,
        "notes": [{"shot": i["shot"], "note": i["note"]} for i in items if i["note"]],
    }
    if approve is None:
        return result
    require(approve == token, "APPROVAL", "意见或工程已改变，请重新预览字幕修改")
    report = revise(db, manifest, f.revision)
    with db.db:
        db.event("caption_feedback", {"cut": data["cut"], "digest": token, "changes": changes})
    return {**result, **report, "state": "APPLIED"}
