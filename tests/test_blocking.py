"""The rehearsal must reflect the story while staying isolated from the model compiler."""

import copy
import math
import random
import tempfile
import unittest
from pathlib import Path

from h3studio.blocking import _foot, clock_hands, clock_time, draw_stage, stage_for, zone
from h3studio.captions import arrange, measure, wrap_lines
from h3studio.draft import create, draft
from h3studio.film import Film
from h3studio.ledger import Ledger
from h3studio.plan import Planner, camera_for, recipe
from h3studio.previz import Board
from h3studio.util import read_json
from tests.test_planning import pretend_done

ASSET = Path(__file__).resolve().parents[1] / "h3studio/resources/minute.json"


class StageTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(ASSET)
        self.f = Film(self.data, Path("."))

    def test_anchor_transition(self):
        stage = stage_for(self.f, "P04")
        self.assertEqual(stage["set"], "platform")
        self.assertEqual(stage["speaker"], "zheng")
        people = {a["id"]: a for a in stage["cast"]}
        self.assertLess(people["zheng"]["x"], people["an"]["x"])
        for person, left, right in [("zheng", ["watch"], []), ("an", [], ["watch"])]:
            self.assertEqual(people[person]["held"], left)
            self.assertEqual(people[person]["after"], right)
        a = stage_for(self.f, "P06")
        self.assertEqual(a["cast"][0]["held"], ["watch"])
        self.assertEqual(a["set_seed"], stage["set_seed"])
        self.assertLess(a["cast"][1]["to"], a["cast"][1]["x"])
        self.assertNotIn("stage", camera_for(self.f, "P04", "h3"))
        self.assertNotIn("stage", camera_for(self.f, "P04", "local"))
        self.assertEqual(stage, camera_for(self.f, "P04", "sim")["stage"])

    def test_the_watch_is_one_minute_slow(self):
        s = stage_for(self.f, "P05")
        self.assertEqual((s["wall_time"], s["watch_time"]), ("18:46", "18:45"))
        h1, m1 = clock_hands(s["wall_time"])
        h2, m2 = clock_hands(s["watch_time"])
        self.assertAlmostEqual(m1 - m2, math.tau / 60)
        self.assertAlmostEqual(h1 - h2, math.tau / 720)
        self.assertEqual(clock_time({"description": "6：08 的时钟"}), "06:08")
        self.assertIsNone(clock_time({"name": "25:76"}))
        board = Board(720, 1280, "Test")
        draw_stage(board, camera_for(self.f, "P05", "sim"), random.Random(1))
        self.assertIn("18:46", board.text())
        self.assertIn("18:45", board.text())

    def test_hold_turn_and_set_variants(self):
        self.assertLess(zone("far left", 0, 2), zone("中左", 0, 2))
        self.assertEqual(zone("center", 1, 2), 0.5)
        self.assertEqual(zone("middle right", 1, 2) + zone("中左", 1, 2), 1)
        self.assertEqual(_foot(100, 650, 0.05, 400, 1), _foot(100, 650, 0.11, 400, 1))
        for kind in ("A boat on the sea.", "A grey room."):
            data = draft(kind, seconds=4)
            f = Film(data, Path("."))
            b = Board(1280, 720, "Test")
            draw_stage(b, camera_for(f, "S001", "sim"), random.Random(3))
            self.assertIn(kind, b.text())
        for k in ("P01", "P02", "P03", "P04", "P06", "platform", "an", "zheng", "watch"):
            b = Board(720, 1280, "Test")
            draw_stage(b, camera_for(self.f, k, "sim"), random.Random(5))
            self.assertGreater(len(b.events), 80)
            self.assertNotIn("nan", b.text().casefold())

    def test_old_board_survives_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = draft("Original rehearsal.", seconds=2)
            f = create(Path(tmp) / "film", data)
            with Ledger(f) as db:
                p = Planner(db).plan()
                job = p["jobs"][0]
                job["camera"].pop("stage")
                job["key"] = recipe(f, job["unit"], "sim", {}, legacy=True)
                db.reserve(p)
                pretend_done(db, job)
                keep = db.task(job["id"])
                self.assertFalse(Planner(db).plan()["jobs"])
                newer = Planner(db).plan(redo=["S001"])
                self.assertIn("stage", newer["jobs"][0]["camera"])
                db.reserve(newer)
                pretend_done(db, newer["jobs"][0])
                Planner(db).choose(newer["jobs"][0]["id"])
                self.assertEqual(Planner(db).choose(keep["id"])["selected"], keep["id"])
                self.assertFalse(Planner(db).plan()["jobs"])


class CaptionTests(unittest.TestCase):
    def test_natural_breaks(self):
        text = "这是你的怀表，里面还有今天的车票。"
        self.assertEqual(wrap_lines(text, 26), ["这是你的怀表，", "里面还有今天的车票。"])
        for sentence in (
            "她说：“我一直都在这里，等迟到的人。”",
            "One spring morning, the station filled with colourful flags.",
            "甲。乙？丙！丁白白戊己庚辛壬癸。",
        ):
            lines = wrap_lines(sentence, 26)
            self.assertEqual("".join(lines).replace(" ", ""), sentence.replace(" ", ""))
            self.assertTrue(all(measure(line) <= 26 and line[0] not in "。！？”，" for line in lines))

    def test_pages_keep_the_window(self):
        cue = {
            "shot": "n",
            "text": "离开车站以后，他才发现还欠她一句告别。窗外的雨停了，列车已驶向清晨。",
            "start": 21,
            "end": 240,
        }
        copy_of_cue = copy.deepcopy(cue)
        pages, issues, style = arrange([cue], [360, 640], 8)
        self.assertFalse(issues)
        self.assertGreater(len(pages), 1)
        self.assertEqual((pages[0]["start"], pages[-1]["end"]), (21, 240))
        self.assertEqual(pages[0]["end"], pages[1]["start"])
        self.assertTrue(all(p["text"].count("\n") <= 1 for p in pages))
        self.assertEqual(cue, copy_of_cue)
        self.assertEqual(style["limit"], 26)
        self.assertEqual(arrange([dict(cue, end=30)], [360, 640], 8)[1], ["UNKNOWN_CAPTION_SPEED_n"])
        self.assertIn("UNKNOWN_CAPTION_FIT_n", arrange([dict(cue, end=22)], [360, 640], 8)[1])
