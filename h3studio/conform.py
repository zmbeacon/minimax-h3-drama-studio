"""Verified, bounded reuse of conform passes. Final audio mix, captions and QC always run."""

from __future__ import annotations

import os
from dataclasses import dataclass

from . import FPS, SAMPLE_RATE
from .util import StudioError, digest, fingerprint, inside, read_json, require, save

# Bump only for changes to the raw segment transform or merge graph.
FORMAT = "conform-1"
DEFAULT_MIB = 4096


@dataclass(frozen=True, slots=True)
class Block:
    key: str
    frames: int
    tail: str
    overlap: int
    n: int
    index: int
    children: tuple = ()

    def segment(self, path):
        return path, self.frames, self.tail, self.overlap


def tree(clips, settings, fan=8):
    """Edit decisions affecting post-only tracks never change a block identity."""
    require(clips and fan >= 2, "CONFORM", "需要至少一个镜头和合法的分组大小")
    profile = fingerprint([FORMAT, FPS, SAMPLE_RATE, settings])
    level = []
    for i, e in enumerate(clips):
        transform = {
            k: e[k] for k in ("shot", "sha256", "frames", "in", "out_exclusive", "speed", "fade_out")
        }
        transform["sound"] = "mute" if e.get("raw_silent") else e["line"]["mode"]
        if "origin" in e:
            transform["source_audio"] = "preserve-v1"
        if "response" in e:
            transform["response"] = e["response"]
        key = fingerprint([profile, "shot", transform])
        level.append(Block(key, e["frames"], e["transition"], e["overlap"], 1, i))
    while len(level) > 1:
        next_level = []
        for start in range(0, len(level), fan):
            group = level[start : start + fan]
            if len(group) == 1:
                next_level.extend(group)
                continue
            tail = group[-1]
            joins = [(item.key, item.tail, item.overlap) for item in group[:-1]]
            key = fingerprint([profile, "join", joins, tail.key])
            frames = sum(item.frames - item.overlap for item in group) + tail.overlap
            next_level.append(
                Block(
                    key,
                    frames,
                    tail.tail,
                    tail.overlap,
                    sum(x.n for x in group),
                    group[0].index,
                    tuple(group),
                )
            )
        level = next_level
    return level[0]


class Conform:
    def __init__(self, root, clips, work, settings, *, mib=DEFAULT_MIB, progress=None):
        require(type(mib) is int and 0 <= mib <= 1048576, "CACHE_BUDGET", "缓存限额必须为非负整数 MiB")
        self.directory = inside(root, ".h3/conform")
        require(not self.directory.is_symlink(), "BAD_PATH", "不使用链接指向的剪辑缓存")
        self.work = work
        self.clips = clips
        self.root = tree(clips, settings)
        self.progress = progress
        self.limit = mib * 1024**2
        self.used = (
            sum(
                p.stat().st_size
                for p in self.directory.glob("*.mkv")
                if not p.is_symlink() and p.is_file()
            )
            if self.limit
            else 0
        )
        self.stats = {
            "enabled": bool(self.limit),
            "limit_mib": mib,
            "reused_shots": 0,
            "rendered_shots": 0,
            "merged_groups": 0,
            "hits": 0,
            "damaged": 0,
            "skipped_writes": 0,
            "new_bytes": 0,
            "root": self.root.key,
        }

    def _files(self, node):
        return inside(self.directory, node.key + ".mkv"), inside(self.directory, node.key + ".json")

    def _read(self, node):
        if not self.limit:
            return None
        file, meta = self._files(node)
        if not file.exists() and not meta.exists():
            return None
        try:
            require(not file.is_symlink() and not meta.is_symlink(), "CACHE", "缓存不能使用软链接")
            info = read_json(meta)
            manifest = info["data"]
            require(
                info["digest"] == fingerprint(manifest)
                and manifest["key"] == node.key
                and manifest["frames"] == node.frames,
                "CACHE",
                "缓存记录与剪辑决策不匹配",
            )
            expected = [
                e["shot"]
                for e in self.clips[node.index : node.index + node.n]
                if e["line"]["mode"] != "mute" and not e.get("raw_silent")
            ]
            require([s["shot"] for s in manifest["levels"]] == expected, "CACHE", "缺少逐镜音轨记录")
            require(
                file.is_file()
                and file.stat().st_size == manifest["bytes"] > 0
                and digest(file) == manifest["sha256"],
                "CACHE",
                "中间片段缺失或损坏",
            )
        except (StudioError, KeyError, TypeError, OSError, ValueError):
            self.stats["damaged"] += 1
            return None
        self.stats["hits"] += 1
        self.stats["reused_shots"] += node.n
        if self.progress:
            self.progress(node.index + node.n, len(self.clips), f"复用 {node.n} 镜")
        return node.segment(file), manifest["levels"]

    def _store(self, node, path, levels):
        if not self.limit:
            return path
        size = path.stat().st_size
        file, meta = self._files(node)
        require(not file.is_symlink() and not meta.is_symlink(), "CACHE", "不覆盖链接文件")
        old = file.stat().st_size if file.is_file() else 0
        if self.used + size - old > self.limit:
            # Never evict selected takes or an existing cache entry to satisfy this cap.
            self.stats["skipped_writes"] += 1
            return path
        data = {
            "key": node.key,
            "frames": node.frames,
            "levels": levels,
            "bytes": size,
            "sha256": digest(path),
        }
        try:
            # The transform was rendered in the private cuts scratch directory. A failed
            # rename leaves that copy usable, even if the cache volume is read-only.
            file.parent.mkdir(exist_ok=True, parents=True)
            os.replace(path, file)
            self.used += size - old
            self.stats["new_bytes"] += size
            save(meta, {"data": data, "digest": fingerprint(data)}, replace=True)
        except OSError:
            self.stats["skipped_writes"] += 1
            if path.is_file():
                return path
            if file.is_file() and digest(file) == data["sha256"]:
                return file
            raise
        return file

    def render(self, segment, merge):
        def visit(node):
            cached = self._read(node)
            if cached:
                return cached
            if not node.children:
                entry = self.clips[node.index]
                if self.progress:
                    self.progress(node.index + 1, len(self.clips), entry["shot"])
                item, reading = segment(entry)
                self.stats["rendered_shots"] += 1
                readings = [reading] if reading else []
            else:
                parts = []
                readings = []
                for child in node.children:
                    item, child_readings = visit(child)
                    parts.append(item)
                    readings += child_readings
                item = merge(parts, self.work / ("group_" + node.key[:24] + ".mkv"))
                self.stats["merged_groups"] += 1
                for tmp, *_ in parts:
                    if tmp.parent == self.work:
                        tmp.unlink(missing_ok=True)
            require(item[1:] == node.segment(None)[1:], "CONFORM", "合成结果与分组决策不符")
            return node.segment(self._store(node, item[0], readings)), readings

        result, levels = visit(self.root)
        require(
            self.stats["rendered_shots"] + self.stats["reused_shots"] == len(self.clips),
            "CONFORM",
            "统计缺失部分片段",
        )
        return result, levels
