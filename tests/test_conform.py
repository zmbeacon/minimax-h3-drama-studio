"""Deterministic render-tree tests plus an actual CPU recut with no hidden redrawing."""

from __future__ import annotations

import copy
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from h3studio.conform import Conform, tree
from h3studio.draft import create, draft
from h3studio.edit import edit
from h3studio.engine import local_run
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.project import revise, snapshot
from h3studio.util import StudioError, digest, read_json, save
from tests.test_media import HAS_MEDIA


def entries(n):
    return [
        {
            "shot": f"A{i}",
            "frames": 120,
            "sha256": f"sha{i}",
            "in": 0,
            "out_exclusive": 120,
            "speed": 1,
            "fade_out": 0,
            "line": {"mode": "ambience", "text": "one"},
            "overlap": 0,
            "transition": "cut",
        }
        for i in range(n)
    ]


class ConformTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "film"
        self.work = self.base / "temporary"
        self.work.mkdir()

    def fake(self, clips, settings=None, mib=8):
        cache = Conform(self.root, clips, self.work, settings or {"backend": "sim"}, mib=mib)

        def leaf(e):
            p = self.work / (e["shot"] + ".mkv")
            p.write_bytes((e["shot"] + e["sha256"]).encode())
            return (p, e["frames"], e["transition"], e["overlap"]), {
                "shot": e["shot"],
                "lufs": -20,
                "peak": -5,
            }

        def group(parts, path):
            path.write_bytes(b"|".join(p.read_bytes() for p, *_ in parts))
            n = sum(seg[1] - seg[3] for seg in parts) + parts[-1][3]
            return path, n, *parts[-1][2:]

        item, levels = cache.render(leaf, group)
        self.assertEqual(len(levels), len(clips))
        self.assertEqual(item[1], cache.root.frames)
        return cache.stats, item[0]

    def test_full_group_reuse_with_partial_rebuild(self):
        clips = entries(19)
        cold, first = self.fake(clips)
        self.assertEqual(cold["rendered_shots"], 19)
        first_sha = digest(first)
        for e in clips:
            e["line"]["text"] = "different captions"
        hit, second = self.fake(clips)
        self.assertEqual((hit["hits"], hit["reused_shots"], hit["merged_groups"]), (1, 19, 0))
        self.assertEqual(digest(second), first_sha)
        clips[8]["sha256"] = "replacement"
        partial, third = self.fake(clips)
        self.assertEqual(
            (partial["rendered_shots"], partial["reused_shots"], partial["merged_groups"]), (1, 18, 2)
        )
        self.assertNotEqual(digest(third), first_sha)
        self.assertEqual(digest(first), first_sha)

    def test_integrity_and_limit(self):
        clips = entries(3)
        a, path = self.fake(clips)
        sha = digest(path)
        path.write_bytes(b"corrupt")
        b, rebuilt = self.fake(clips)
        self.assertEqual((b["damaged"], b["reused_shots"]), (1, 3))
        self.assertEqual(digest(rebuilt), sha)
        meta = path.with_suffix(".json")
        record = read_json(meta)
        record["data"]["levels"][0]["lufs"] = -9
        save(meta, record, replace=True)
        c, _ = self.fake(clips)
        self.assertEqual(c["damaged"], 1)
        d, _ = self.fake(clips, mib=0)
        self.assertFalse(d["enabled"])
        self.assertEqual((d["rendered_shots"], d["new_bytes"]), (3, 0))
        with self.assertRaises(StudioError):
            self.fake(clips, mib=-1)
        with patch("h3studio.conform.os.replace", side_effect=PermissionError("blocked")):
            fallback, result = self.fake(entries(1), {"backend": "local"})
            self.assertTrue(result.exists())
            self.assertEqual(fallback["skipped_writes"], 1)

    def test_cap_does_not_evict(self):
        clips = entries(1)
        _, saved = self.fake(clips)
        checksum = digest(saved)
        (saved.parent / "other.mkv").write_bytes(bytes(1024**2))
        clips[0]["sha256"] = "other"
        again, path = self.fake(clips, mib=1)
        self.assertEqual(again["skipped_writes"], 1)
        self.assertEqual(path.parent, self.work)
        self.assertEqual(checksum, digest(saved))

    def test_cache_boundaries(self):
        clips = entries(9)
        profile = {"backend": "sim", "size": [640, 360], "tools": "ffmpeg"}
        base = tree(clips, profile)
        self.assertEqual(base.frames, 1080)
        changes = {
            "sha256": "different",
            "in": 1,
            "out_exclusive": 119,
            "fade_out": 8,
            "speed": 1.2,
            "frames": 112,
            "line": {"mode": "mute"},
        }
        for attr, val in changes.items():
            variation = copy.deepcopy(clips)
            variation[0][attr] = val
            self.assertNotEqual(tree(variation, profile).key, base.key, attr)
        for extra in ({"backend": "loop"}, {"size": [360, 640]}, {"tools": "new ffmpeg"}):
            self.assertNotEqual(tree(clips, profile | extra).key, base.key)
        clips[7].update(overlap=12, transition="dissolve")
        altered = tree(clips, profile)
        self.assertNotEqual(altered.key, base.key)
        self.assertEqual(altered.children[0].key, base.children[0].key)
        self.assertEqual(altered.frames, 1068)

    @unittest.skipUnless(HAS_MEDIA, "Requires CPU FFmpeg")
    def test_real_recut_and_snapshot_excludes_cache(self):
        data = draft("One. Two.", seconds=7)
        data["chapters"][0]["shots"][0]["caption"] = "One."
        f = create(self.root, data)
        with Ledger(f) as db:
            local_run(db, Planner(db).plan())
            first = edit(db, "sim")
            self.assertEqual(first["cache"]["rendered_shots"], 2)
            updated = copy.deepcopy(data)
            updated["chapters"][0]["shots"][0]["caption"] = "Changed."
            revise(db, updated, f.revision)
        with Ledger(Film.load(self.root)) as db:
            self.assertFalse(Planner(db).plan()["jobs"])
            with (
                patch("h3studio.edit._segment", side_effect=AssertionError("unneeded conform")),
                patch("h3studio.edit._merge", side_effect=AssertionError("unneeded merge")),
            ):
                second = edit(db, "sim")
            self.assertEqual(second["cache"]["reused_shots"], 2)
            self.assertNotEqual(first["files"]["film.mp4"], second["files"]["film.mp4"])
            normal = edit(db, "sim", cache_mib=0)
            self.assertEqual(normal["files"]["film.mp4"], second["files"]["film.mp4"])
            self.assertEqual(normal["qc"], second["qc"])
            archive = self.base / "portable.zip"
            snapshot(db, archive)
            with zipfile.ZipFile(archive) as z:
                self.assertFalse(any("conform/" in k for k in z.namelist()))
            raw = db.task(db.heads("sim")["S001"])
            (db.root / raw["path"]).write_bytes(b"damaged source")
            with self.assertRaises(StudioError) as error:
                edit(db, "sim")
            self.assertEqual(error.exception.code, "STALE")
