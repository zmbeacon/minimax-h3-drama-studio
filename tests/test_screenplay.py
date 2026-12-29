"""Import tests use original short text with different marks, scripts and directions."""

import unittest
from pathlib import Path

from h3studio.film import Film
from h3studio.screenplay import _split, import_script, parse
from h3studio.util import StudioError


class ScreenplayTests(unittest.TestCase):
    def test_fountain_and_chinese(self):
        example = Path(__file__).resolve().parents[1] / "examples/last-message.fountain"
        story = import_script(example.read_text("utf-8"), aspect="portrait")
        film = Film(story, Path.cwd())
        self.assertEqual(story["title"], "风停以后")
        self.assertEqual(len(film.chapters), 2)
        self.assertEqual(len(film.shots), 5)
        self.assertEqual(film.shots["S0002"]["speech"]["delivery"], "压低声音")
        self.assertEqual(film.shots["S0002"]["speech"]["mode"], "native")
        self.assertEqual(film.shots["S0005"]["speech"]["mode"], "voiceover")
        self.assertEqual(film.shots["S0002"]["positions"], film.shots["S0003"]["positions"])
        self.assertEqual(film.shots["S0002"]["notes"], "Script line 8")
        self.assertEqual(film.data["aspect"], "portrait")
        self.assertEqual(film.frames, 630)

    def test_header_comments_action_time_and_named_offscreen(self):
        title, scenes = parse(
            "\ufeffTitle: Coast\r\n   Guard\r\nAuthor: A\r\n[[drop\nblock]]\n# day\n= card\nINT. CABIN - NIGHT\n!DAY: ONE\n\nAMY (V.O.)\n(softly)\n23:30\ncome home.\n\n> CUT TO:\n\n.Elsewhere\n@Red Bird: I see you.\n\n>End<"
        )
        self.assertEqual(title, "Coast Guard")
        self.assertEqual([s["name"] for s in scenes], ["CABIN - NIGHT", "Elsewhere"])
        action, off = scenes[0]["events"]
        self.assertEqual(action["text"], "DAY: ONE")
        self.assertEqual(off["text"], "23:30 come home.")
        self.assertTrue(off["off"])
        self.assertEqual(off["direction"], "softly")
        self.assertEqual(scenes[1]["events"][0]["actor"], "Red Bird")
        self.assertEqual(scenes[1]["events"][1]["text"], "End")
        self.assertEqual(
            parse("外景：码头\n阿临（画外音）：我还在。")[1][0]["events"][0]["actor"], "阿临"
        )

    def test_repeated_places_and_actors_merge(self):
        d = import_script(
            "EXT. DECK\n\nAMY\nHello.\n\n.Offshore\n@Amy (O.S.)\nWait.\n\nEXT. Deck\n@amy: I'm back.\n",
            title="Bridge",
        )
        film = Film(d, Path.cwd())
        self.assertEqual(len(film.assets), 3)
        self.assertEqual(film.data["language"], "English")
        self.assertEqual(film.shots["S0001"]["scene"], film.shots["S0003"]["scene"])
        self.assertEqual(len({s["speech"]["actor"] for s in film.shots.values()}), 1)
        self.assertTrue(film.shots["S0001"]["positions"])
        self.assertFalse(film.shots["S0002"]["positions"])

    def test_long_scene_splits_and_keeps_words(self):
        line = "望向西边，窗外依然没有风。" * 18
        s = import_script("阿临：" + line + "\n" + "一步。\n" * 244)
        film = Film(s, Path.cwd())
        self.assertEqual(len(film.chapters), 2)
        self.assertEqual(len(film.chapters["C001"]), 240)
        self.assertEqual("".join(t["speech"].get("text", "") for t in film.shots.values()), line)
        words = "north east south west " * 78
        self.assertEqual(" ".join(_split(words, 32)).split(), words.split())
        self.assertEqual(list(_split("hello" + " " * 500 + "goodbye", 40)), ["hello", "goodbye"])

    def test_forced_breaks_and_rejections_point_to_source(self):
        for bad in (
            "",
            "# section",
            "/* test",
            "[[",
            "@bad",
            "AMY ^\ntest",
            ".\n!test",
            "!",
            "@" + "n" * 99 + "\nhello",
            "@L\n(" + ("a" * 513) + ")\nHi.",
        ):
            with self.subTest(bad=bad), self.assertRaises(StudioError):
                parse(bad)
        for bad in (
            "\n".join(f"@A{i}: Hello" for i in range(9)),
            "一。\n" * 1201,
            ".here\nact.\n" * 257,
        ):
            with self.assertRaises(StudioError):
                import_script(bad)
        f = Film(import_script("\n".join(f"@A{i}: Hello" for i in range(7))), Path.cwd())
        self.assertEqual(len(f.shots["S0001"]["positions"]), 7)
