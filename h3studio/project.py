"""Project revisions and portable snapshots independent of a runtime or external account."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from .draft import storyboard
from .film import Film
from .ledger import Ledger
from .util import canonical, digest, inside, loads, put_text, read_json, require, save, staged_file


def revise(db: Ledger, data, base):
    old = db.film
    target = Film(data, db.root)
    if "origin" in target.data:
        verify_origin(target)
    require(target.id == old.id, "PROJECT_ID", "修改不能跨工程")
    require(
        base == old.revision == Film.load(db.root).revision,
        "PLAN_CHANGED",
        "剧本已变化，拒绝丢弃其他修改",
    )
    old_names = old.parents.keys()
    new_names = target.parents.keys()
    changed = [k for k in target.parents if k not in old_names or target.compiled(k) != old.compiled(k)]
    assets = {k for k in target.assets if target.assets[k] != old.assets.get(k)}
    for k in target.parents:
        if assets.intersection(target.refs(k)) and k not in changed:
            changed.append(k)
    report = {
        "revision": target.revision,
        "previous": base,
        "camera_changes": changed,
        "removed": sorted(old_names - new_names),
        "downstream": target.affected(changed),
        "warnings": target.warnings,
    }
    if base != target.revision:
        with db.db:
            db.db.execute(
                "INSERT OR IGNORE INTO versions VALUES(?,datetime('now'),?)",
                (target.revision, canonical(target.data).decode()),
            )
            db.event("edit", report)
        save(inside(db.root, "film.json"), target.data, replace=True)
        put_text(inside(db.root, "storyboard.md"), storyboard(target), replace=True)
    return report


def verify_origin(film):
    event = inside(film.root, "source-map.json")
    require(event.is_file(), "DAMAGED", "缺少原片切分记录 source-map.json")
    from .util import fingerprint

    doc = read_json(event)
    require(
        isinstance(doc, dict)
        and doc.get("approval")
        == film.data["origin"]["analysis"]
        == fingerprint({k: v for k, v in doc.items() if k != "approval"})
        and doc["sha256"] == film.data["origin"]["sha256"]
        and doc["frames"] == film.data["origin"]["frames"],
        "DAMAGED",
        "原片切分记录已被修改",
    )
    records = {item["id"]: (item["start"], item["frames"]) for item in doc["segments"]}
    for k, shot in film.shots.items():
        if "source_in" in shot:
            require(
                records.get(k) == (shot["source_in"], shot["source_frames"]),
                "SOURCE_RANGE",
                f"{k} 原片信息不匹配，请通过 trim 和 frames 改变剪辑区间",
            )


def _source_files(db):
    # Explicit allow list. Never recurse over a user's untracked files or home folder.
    paths = {"film.json"}
    if "origin" in db.film.data:
        verify_origin(db.film)
        paths.add("source-map.json")
    paths.update(asset["file"] for asset in db.film.assets.values() if "file" in asset)
    for row in db.rows("SELECT * FROM tasks WHERE path IS NOT NULL"):
        rel = row["path"]
        path = inside(db.root, rel)
        require(path.is_file() and digest(path) == row["checksum"], "DAMAGED", f"镜头缺失或损坏 {rel}")
        paths.add(rel)
        for child in ("sheet.jpg", "take.json"):
            if (path.parent / child).is_file():
                paths.add((path.parent / child).relative_to(db.root).as_posix())
        aligned = inside(db.root, f".h3/alignment/{row['unit']}-{row['checksum']}.json")
        if aligned.is_file():
            paths.add(aligned.relative_to(db.root).as_posix())
    signed = {}
    for row in db.rows("SELECT payload FROM events WHERE action='delivery'"):
        e = loads(row["payload"])
        signed[e["cut"]] = e.get("evidence_sha")
    for row in db.rows("SELECT id FROM exports"):
        r = db.export(row["id"])
        for rel, expected in r.get("post_inputs", {}).items():
            if expected and rel.startswith(".h3/speech/") and rel.endswith(".wav"):
                p = inside(db.root, rel)
                if p.is_file() and digest(p) == expected:
                    paths.add(rel)
        for name, sha in r["files"].items():
            rel = r["folder"] + "/" + name
            path = inside(db.root, rel)
            require(path.is_file() and digest(path) == sha, "DAMAGED", f"导出损坏 {rel}")
            paths.add(rel)
        manifest = r["folder"] + "/cut.json"
        require(read_json(inside(db.root, manifest)) == r, "DAMAGED", f"剪辑清单已改变 {manifest}")
        paths.add(manifest)
        delivery = inside(db.root, "deliveries/" + r["id"])
        if r["id"] in signed:
            for name, sha in {**r["files"], "acceptance.json": signed[r["id"]]}.items():
                rel = (delivery / name).relative_to(db.root).as_posix()
                p = inside(db.root, rel)
                require(p.is_file() and digest(p) == sha, "DAMAGED", f"交付文件已改变 {rel}")
                paths.add(rel)
    for rel in paths:
        p = inside(db.root, rel)
        require(
            p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(db.root),
            "DAMAGED",
            f"缺失素材或链接 {rel}",
        )
        yield rel, p


def snapshot(db, destination):
    require(not destination.resolve().is_relative_to(db.root), "SNAPSHOT", "备份必须放在工程外")
    require(
        not db.rows("SELECT 1 FROM tasks WHERE state IN ('QUEUED','AWAITING','RUNNING','UNKNOWN')"),
        "UNSETTLED",
        "请先核对未完成批次再做可迁移快照",
    )
    require(Film.load(db.root).revision == db.film.revision, "PLAN_CHANGED", "剧本已变化")
    hashes = {}
    with tempfile.TemporaryDirectory(dir=db.base) as td:
        local = Path(td) / "ledger.sqlite3"
        backup = sqlite3.connect(local)
        try:
            db.db.backup(backup)
        finally:
            backup.close()
        with staged_file(destination) as draft:
            with zipfile.ZipFile(draft, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as store:
                for rel, p in [*_source_files(db), (".h3/ledger.sqlite3", local)]:
                    hashes[rel] = digest(p)
                    store.write(p, rel)
                store.writestr(
                    "h3-manifest.json",
                    canonical({"schema": 2, "files": hashes, "revision": db.film.revision}),
                )
            verify_snapshot(draft)
    return {"sha256": digest(destination), "files": len(hashes), "file": str(destination)}


def verify_snapshot(archive, extract=None):
    with zipfile.ZipFile(archive) as z:
        members = z.infolist()
        names = {entry.filename for entry in members}
        require(
            len({k.casefold() for k in names}) == len(members) and "h3-manifest.json" in names,
            "SNAPSHOT",
            "备份清单缺失或文件名冲突",
        )
        require(z.getinfo("h3-manifest.json").file_size <= 32 * 1024**2, "SIZE", "清单过大")
        manifest = loads(z.read("h3-manifest.json"))
        require(
            manifest["schema"] == 2
            and set(manifest["files"]) == names - {"h3-manifest.json"}
            and {"film.json", ".h3/ledger.sqlite3"} <= names,
            "SNAPSHOT",
            "备份内容不完整",
        )
        if extract:
            require(
                sum(e.file_size for e in members) < shutil.disk_usage(extract).free,
                "DISK",
                "恢复空间不足",
            )
        for rel, expected in manifest["files"].items():
            require(
                rel in {"film.json", ".h3/ledger.sqlite3", "source-map.json"}
                or rel.startswith(
                    ("takes/", "cuts/", "assets/", "deliveries/", ".h3/alignment/", ".h3/speech/")
                ),
                "SNAPSHOT",
                "备份含不支持的路径",
            )
            path = inside(extract or archive.parent, rel)
            if extract:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out, z.open(rel) as src:
                    shutil.copyfileobj(src, out)
                actual = digest(path)
            else:
                with z.open(rel) as src:
                    actual = hashlib.file_digest(src, "sha256").hexdigest()
            require(expected == actual, "SNAPSHOT", f"{rel} 校验失败")
        return manifest


def restore(archive, expected, destination):
    require(not destination.exists(), "EXISTS", "恢复只能使用全新目录")
    require(digest(archive) == expected, "SNAPSHOT", "请核对可信备份校验值")
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "restore"
        stage.mkdir()
        manifest = verify_snapshot(archive, stage)
        f = Film.load(stage)
        require(f.revision == manifest["revision"], "SNAPSHOT", "剧本版本不匹配")
        (stage / "assets").mkdir(exist_ok=True)
        put_text(stage / "storyboard.md", storyboard(f))
        with Ledger(f) as db:
            require(
                db.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                and not db.rows("PRAGMA foreign_key_check"),
                "SNAPSHOT",
                "制作记录损坏",
            )
            list(_source_files(db))
        require(not destination.exists(), "EXISTS", "恢复目录已被占用")
        os.rename(stage, destination)
    return {"project": str(destination), "files": len(manifest["files"]), "revision": f.revision}
