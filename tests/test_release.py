"""Rebuild public files twice. Nothing in a user's work area is recursively published."""

import tempfile
import unittest
import zipfile
from pathlib import Path

from h3studio.util import StudioError
from tools.release import PRIVATE, SKILL, STEM, build, check_contract, make_files, sources


class Bundles(unittest.TestCase):
    def test_clean_and_deterministic(self):
        public = sources()
        check_contract(public)
        with tempfile.TemporaryDirectory() as d:
            first = Path(d) / "第一版"
            summary = build(first)
            repeat = Path(d) / "another"
            repeat.mkdir()
            self.assertEqual(summary["smoke"], "PASS")
            self.assertEqual(make_files(repeat), summary["files"])
            self.assertRaises(StudioError, build, first)
            with zipfile.ZipFile(first / (STEM + "-source.zip")) as src:
                names = {name.removeprefix(STEM + "/") for name in src.namelist()}
                self.assertEqual(names, set(public))
                for name in names:
                    self.assertFalse(name.startswith((".work/", "studio-data/", "dist/", ".git/")))
                    self.assertNotIn(".h3/", name)
                    self.assertNotIn(
                        Path(name).suffix, (".mp4", ".mp3", ".wav", ".safetensors", ".pyz", ".sqlite3")
                    )
            with zipfile.ZipFile(next(first.glob("*skill.zip"))) as skill:
                self.assertIn(SKILL + "/scripts/studio.pyz", skill.namelist())
                self.assertIn(SKILL + "/SKILL.md", skill.namelist())
                self.assertIn(SKILL + "/LICENSE", skill.namelist())

    def test_privacy_patterns(self):
        for text in ["C:" + "/Us" + "ers/name", "/ho" + "me/name/file", "ghp_" + "X" * 40]:
            self.assertTrue(PRIVATE.search(text.encode("utf-8")))
