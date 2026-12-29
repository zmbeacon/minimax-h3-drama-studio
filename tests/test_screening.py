"""Independent screening bundles expose the public edit and notes routing only."""

import base64
import hashlib
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from h3studio.board import notes, screening
from h3studio.draft import create, draft
from h3studio.edit import edit
from h3studio.engine import local_run
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.util import StudioError, save
from tests.test_media import HAS_MEDIA


@unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
class Screening(unittest.TestCase):
    def test_portable_review_does_not_publish_originals(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            d = draft("draft-only secret", title="Screening", seconds=2)
            d["chapters"][0]["shots"][0].update(caption="On screen.", notes="internal only")
            f = create(base / "project", d)
            pack = base / "share.zip"
            with Ledger(f) as db:
                self.assertRaises(StudioError, screening, db, "sim", pack)
                local_run(db, Planner(db).plan())
                r = edit(db, "sim", burn=False)
                other = local_run(db, Planner(db).plan(redo=["S001"]))["rendered"][0]
                result = screening(db, "sim", pack)
                self.assertFalse(result["sent"])
                self.assertFalse(result["includes_raw"])
                self.assertRaises(StudioError, screening, db, "sim", pack)
                with zipfile.ZipFile(pack) as z:
                    self.assertEqual(set(z.namelist()), {"index.html", "film.mp4", "captions.srt"})
                    self.assertEqual(
                        hashlib.sha256(z.read("film.mp4")).hexdigest(), r["files"]["film.mp4"]
                    )
                    html = z.read("index.html").decode()
                    for private in (
                        "draft-only secret",
                        "internal only",
                        other["take"],
                        "takes/S001",
                        ".h3/",
                        "ledger.sqlite3",
                        str(base),
                    ):
                        self.assertNotIn(private, html)
                    self.assertIn("On screen.", html)
                    js = html.split("<script>")[-1].split("</script>")[0]
                    token = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
                    self.assertIn("sha256-" + token, html)
                    model = json.loads(
                        re.search(
                            r'<script id="model" type="application/json">(.*?)</script>', html, re.S
                        )[1]
                    )
                    self.assertTrue(model["screening"])
                    self.assertEqual(model["assets"], [])
                    self.assertFalse(model["shots"][0]["takes"])
                    self.assertEqual(model["cut"]["media"], "film.mp4")
                item = {"shot": "S001", "note": "Hold.", "take": model["shots"][0]["selection"]}
                save(
                    base / "notes.json",
                    {
                        "format": "h3-review-1",
                        "project": f.id,
                        "revision": f.revision,
                        "backend": "sim",
                        "cut": r["id"],
                        "items": [item],
                    },
                )
                self.assertEqual(notes(db, base / "notes.json")["submitted"], 0)
                Planner(db).choose(other["take"])
                self.assertRaises(StudioError, notes, db, base / "notes.json")
                self.assertRaises(StudioError, screening, db, "sim", base / "not-current.zip")
