import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from h3studio.draft import create, demo
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.selection import adopt
from h3studio.util import StudioError
from tests.test_planning import shoot


class Sets(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.f = create(Path(folder.name) / "project", demo())
        self.db = Ledger(self.f).__enter__()
        self.addCleanup(self.db.__exit__, None, None, None)
        shoot(self.db)
        self.original = self.db.heads("sim")
        self.plan = shoot(self.db, redo=["S04", "S05"])
        self.takes = [j["id"] for j in self.plan["jobs"]]
        self.ticket = self.db.task(self.takes[0])["ticket"]

    def call(self, **args):
        return adopt(self.db, "sim", **args)

    def error(self, code, **args):
        with self.assertRaises(StudioError) as caught:
            self.call(**args)
        self.assertEqual(caught.exception.code, code)

    def test_related_set_in_reversed_order_and_undo(self):
        self.error("STALE", takes=[self.takes[1]])
        before = self.call(takes=self.takes[::-1])
        self.assertEqual([c["unit"] for c in before["changes"]], ["S04", "S05"])
        self.assertFalse(before["needs_review"])
        self.assertEqual(self.original, self.db.heads("sim"))
        self.assertEqual(before["submitted"], 0)
        result = self.call(takes=self.takes, apply=before["approval"], reason="matched action")
        self.assertTrue(result["applied"])
        self.assertFalse(Planner(self.db).plan()["jobs"])
        self.assertEqual(self.db.heads("sim")["S05"], self.takes[1])
        restore = self.call(undo=result["event"])
        self.call(undo=result["event"], apply=restore["approval"])
        self.assertEqual(self.db.heads("sim"), self.original)
        self.assertFalse(Planner(self.db).plan()["jobs"])
        self.error("SELECTION_CHANGED", undo=result["event"])

    def test_rollback_when_event_record_fails(self):
        p = self.call(ticket=self.ticket)
        seq = self.db.events_count()
        with patch.object(self.db, "event", side_effect=RuntimeError("full disk")):
            with self.assertRaises(RuntimeError):
                self.call(ticket=self.ticket, apply=p["approval"])
        self.assertEqual(self.db.heads("sim"), self.original)
        self.assertEqual(self.db.events_count(), seq)
        result = self.call(ticket=self.ticket, apply=p["approval"])
        self.assertTrue(result["applied"])
        self.error("NO_CHANGE", ticket=self.ticket)

    def test_invalid_or_changed_take_is_not_accepted(self):
        self.error("DUPLICATE_UNIT", takes=[self.takes[0], self.original["S04"]])
        self.error("SCOPE", takes=[self.takes[0]] * 2)
        self.error("NO_SELECTION", undo=999)
        self.error("APPROVAL", takes=self.takes, apply="wrong")
        one = self.call(takes=self.takes[:1])
        self.assertEqual(one["needs_review"], ["S05"])
        self.assertFalse(one["applied"])
        p = self.call(ticket=self.ticket)
        shoot(self.db, redo=["S06"])
        self.error("APPROVAL", ticket=self.ticket, apply=p["approval"])
        current = self.call(ticket=self.ticket)
        (self.f.root / self.db.task(self.takes[1])["path"]).write_bytes(b"changed")
        self.error("CORRUPT", ticket=self.ticket, apply=current["approval"])
        self.assertEqual(self.db.heads("sim"), self.original)

    def test_reserved_downstream_and_other_channels(self):
        other = shoot(self.db, "loop", only=["lin"])
        self.error("WRONG_CHANNEL", takes=[other["jobs"][0]["id"]])
        self.db.reserve(Planner(self.db).plan(redo=["S05"]))
        self.error("UNSETTLED", takes=self.takes[:1])

    def test_corrupt_recent_head_finds_older_working_copy_before_reshoot(self):
        before = self.call(ticket=self.ticket)
        self.call(ticket=self.ticket, apply=before["approval"])
        path = self.f.root / self.db.task(self.takes[0])["path"]
        path.write_bytes(b"")
        with self.assertRaises(StudioError) as caught:
            Planner(self.db).plan(only=["S04"])
        self.assertEqual(caught.exception.code, "CHOOSE_AVAILABLE")
        self.assertEqual(caught.exception.details["take"], self.original["S04"])
        later = Planner(self.db).plan(redo=["S04"])
        self.assertEqual(later["jobs"][0]["take_number"], 3)
