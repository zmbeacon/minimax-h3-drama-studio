import base64
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from h3studio.board import notes, review_page
from h3studio.cli import main
from h3studio.distribute import kit
from h3studio.draft import create, demo, draft
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.project import restore, revise, snapshot
from h3studio.util import StudioError, canonical, digest, read_json, save
from tests.test_planning import shoot


class ProjectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.project = self.base / "书房 [one]"
        self.film = create(self.project, demo())

    def test_snapshots_copy_only_tracked_assets(self):
        (self.project / ".session_state.json").write_text("private", encoding="utf-8")
        with Ledger(self.film) as db:
            # Planning data and no selected media
            snap = snapshot(db, self.base / "first.zip")
        with zipfile.ZipFile(snap["file"]) as z:
            self.assertEqual(set(z.namelist()), {"film.json", ".h3/ledger.sqlite3", "h3-manifest.json"})
        restored = self.base / "new"
        with self.assertRaises(StudioError):
            restore(Path(snap["file"]), "wrong", restored)
        self.assertFalse(restored.exists())
        restore(Path(snap["file"]), snap["sha256"], restored)
        self.assertEqual(Film.load(restored).revision, self.film.revision)
        with self.assertRaises(StudioError):
            restore(Path(snap["file"]), snap["sha256"], restored)

    def test_rejected_corrupt_manifest(self):
        archive = self.base / "damaged.zip"
        target = self.base / "out"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("film.json", canonical(demo()))
            z.writestr(".h3/ledger.sqlite3", b"1234")
            z.writestr(
                "h3-manifest.json",
                canonical(
                    {"schema": 2, "files": {"film.json": "wrong", ".h3/ledger.sqlite3": "changed"}}
                ),
            )
        with self.assertRaises(StudioError):
            restore(archive, digest(archive), target)
        self.assertFalse(target.exists())

    def test_back_to_revision(self):
        f = self.film
        updated = demo()
        updated["chapters"][1]["shots"][0]["visual"] = "Switch"
        with Ledger(f) as db:
            self.assertRaises(StudioError, revise, db, updated, "different")
            result = revise(db, updated, f.revision)
            self.assertEqual(result["camera_changes"], ["S04"])
            self.assertEqual(result["downstream"], ["S05"])
        f2 = Film.load(self.project)
        with Ledger(f2) as db:
            info = revise(db, db.revision(f.revision), f2.revision)
            self.assertEqual(info["revision"], f.revision)
        self.assertEqual(Film.load(self.project).revision, f.revision)

    def test_storyroom_and_notes(self):
        data = demo()
        data["title"] = "A </script> / film"
        save(self.project / "film.json", data, replace=True)
        f = Film.load(self.project)
        with Ledger(f) as db:
            report = review_page(db, "sim")
            page = Path(report["file"]).read_text("utf-8")
            self.assertNotIn(data["title"], page)
            self.assertNotIn("http://", page)
            js = page.rsplit("<script>", 1)[1].split("</script>", 1)[0]
            self.assertIn(
                "sha256-" + base64.b64encode(hashlib.sha256(js.encode()).digest()).decode(), page
            )
            body = json.loads(
                re.search(r'id="model" type="application/json">(.+)</script><script>', page)[1]
            )
            self.assertEqual(body["title"], data["title"])
            info = {
                "project": f.id,
                "revision": f.revision,
                "format": "h3-review-1",
                "backend": "sim",
                "cut": None,
                "items": [{"shot": "S04", "take": None, "note": "只调这一镜"}],
            }
            path = self.base / "notes.json"
            save(path, info)
            self.assertEqual(notes(db, path)["submitted"], 0)
            self.assertEqual(db.usage("sim")["jobs"], 0)
            shoot(db)
            with self.assertRaises(StudioError):
                notes(db, path)

    def test_snapshot_refuses_unknown_work(self):
        with Ledger(self.film) as db:
            db.reserve(Planner(db, "loop").plan(only=["lin"]))
            with self.assertRaises(StudioError):
                snapshot(db, self.base / "no.zip")

    def test_cli_actionability(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["plan", str(self.project), "--only", "missing"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["code"], "UNKNOWN_UNIT")
        with patch("shutil.which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["doctor", "--task", "plan"]), 0)
            self.assertEqual(main(["doctor", "--task", "edit"]), 1)
            self.assertEqual(main(["board", str(self.project)]), 0)

    def test_zipapp_runs_away_from_repo(self):
        first = kit(self.base / "kit1")
        second = kit(self.base / "kit2")
        self.assertEqual(first["sha256"], second["sha256"])
        app = Path(first["runtime_file"])
        self.assertEqual(first["sha256"], digest(app))
        notebook = read_json(Path(first["notebook"]))
        self.assertNotIn("accelerator", notebook["metadata"])
        self.assertTrue(all(c.get("outputs", []) == [] for c in notebook["cells"]))
        code = "\n".join("".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code")
        self.assertIn(first["sha256"], code)
        self.assertIn('CONSENT = ""', code)
        self.assertNotIn("cloudflared", code)
        for args in [
            ["plan", str(self.project), "--backend", "h3", "--casting", "--graphs"],
            ["doctor", "--task", "plan"],
            ["board", str(self.project), "--html"],
        ]:
            p = subprocess.run(
                [sys.executable, "-I", str(app), *args],
                cwd=self.base,
                check=False,
                capture_output=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(json.loads(p.stdout)["ok"])

    def test_schema_document(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("jsonschema optional")
        from h3studio.contract import FILM

        Draft202012Validator.check_schema(FILM)
        for spec in [demo(), draft("Story")]:
            Draft202012Validator(FILM).validate(spec)
