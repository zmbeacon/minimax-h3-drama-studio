"""The public distribution contains reviewed project files only."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from h3studio.distribute import module_blobs, notebook
from h3studio.publication import RUNTIME_FILES, public_text
from h3studio.util import StudioError, json_text
from tools import release


class PublicationTests(unittest.TestCase):
    def test_never_collects_sibling_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            public = release.sources()
            for name, content in public.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            for f in [
                "h3studio/notes.py",
                "h3studio/resources/private.json",
                "docs/unpublished.md",
                "tests/local.py",
                "examples/my-project.json",
                release.HOST + "/assets/private.json",
            ]:
                (root / f).write_text("PRIVATE FIXTURE", encoding="utf-8")
            with (
                patch.object(release, "ROOT", root),
                patch("h3studio.distribute.importlib.resources.files", return_value=root / "h3studio"),
            ):
                self.assertEqual(public, release.sources())
                runtime = module_blobs()
                self.assertNotIn(b"PRIVATE FIXTURE", b"".join(runtime.values()))
                self.assertEqual(
                    set(runtime), {"h3studio/" + k for k in RUNTIME_FILES} | {"__main__.py"}
                )
                (root / "h3studio/cli.py").write_bytes(b"example" + b"@" + b"host.invalid")
                self.assertRaises(StudioError, module_blobs)
                self.assertRaises(StudioError, release.sources)
                (root / "h3studio/cli.py").unlink()
                self.assertRaises(StudioError, module_blobs)
                self.assertRaises(StudioError, release.sources)

    def test_no_private_values_in_diagnostics(self):
        values = [
            "name" + "@" + "host.invalid",
            "D:" + "/Work/account/file",
            "C:" + "/temp/file.txt",
            "/ho" + "me/name",
            "https://docs.google.com/document/d/" + "x" * 22,
            "?access_" + "token=" + "x" * 30,
            "https://hooks.slack.com/services/" + "x" * 25,
            "/Us" + "ers/name/notes",
            "ghp_" + "X" * 32,
            "sk-" + "x" * 32,
            "https://" + "user:pwd" + "@" + "host.invalid",
            "https://drive.google.com/file/d/" + "x" * 24,
            "1" + "38" + "0" * 8,
        ]
        for value in values:
            with self.assertRaises(StudioError) as error:
                public_text("test.md", value.encode())
            self.assertEqual(error.exception.code, "RELEASE_PRIVACY")
            self.assertNotIn(value, str(error.exception))
        self.assertEqual(public_text("demo.md", b"line\r\n"), b"line\n")
        self.assertRaises(StudioError, public_text, "bad.md", b"\x00PNG")

    def test_binary_and_hidden_text_are_rejected(self):
        for data in (b"\xff\xed", b"one\rtwo", "hidden\u202eabc".encode(), b"hello\x1b[0m"):
            with self.assertRaises(StudioError) as error:
                public_text("unexpected.md", data)
            self.assertEqual(error.exception.code, "RELEASE_FILE")

    def test_only_a_blank_notebook_is_allowed(self):
        signature = "a" * 64
        note = notebook(signature)
        raw = json_text(note).encode()
        self.assertEqual(release.checked_notebook(raw, signature), raw)
        self.assertRaises(StudioError, release.checked_notebook, raw, "b" * 64)
        note["cells"][1]["outputs"] = [{"text": "PRIVATE FIXTURE"}]
        self.assertRaises(StudioError, release.checked_notebook, json_text(note).encode(), signature)
        note["cells"][1]["outputs"] = []
        note["metadata"]["session"] = "PRIVATE FIXTURE"
        self.assertRaises(StudioError, release.checked_notebook, json_text(note).encode(), signature)
