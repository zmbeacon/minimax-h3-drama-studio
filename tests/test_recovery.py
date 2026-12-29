"""Inspect interrupted transfers without consuming a receipt or allocating another batch."""

import tempfile
import unittest
from pathlib import Path

from h3studio.cli import dispatch, parser
from h3studio.draft import create, draft
from h3studio.exchange import LoopRenderer, packet_for, receipt_base, receive, run_packet
from h3studio.ledger import Ledger
from h3studio.plan import Planner
from h3studio.recovery import inspect_return, resume_loop
from h3studio.util import StudioError, read_json, save
from tests.test_media import HAS_MEDIA


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.f = create(self.root, draft("The greenhouse.", seconds=9))
        with Ledger(self.f) as db:
            p = Planner(db, "loop").plan()
            self.pack = packet_for(db, p, p["approval"])
            self.ticket = self.pack["ticket"]
            self.t = db.ticket(self.ticket)
        self.folder = self.root / "inbox" / self.ticket
        self.worker = LoopRenderer(self.f.id)

    def call(self, *args):
        return dispatch(parser().parse_args([str(x) for x in args]))

    def run_packet(self):
        return run_packet(
            Path(self.pack["folder"]), self.pack["digest"], self.root / "inbox", self.worker
        )

    def audit(self):
        return self.call("inspect-return", self.root, self.ticket, self.folder)

    def test_intent_without_ack_stops_before_any_replay(self):
        def crash(job, *_):
            self.worker.submitted.append(job["id"])
            raise ConnectionError("did it get through?")

        self.worker.submit = crash
        self.assertRaises(ConnectionError, self.run_packet)
        before = self.audit()
        self.assertEqual(before["state"], "INCOMPLETE")
        self.assertEqual(before["counts"], {"UNKNOWN_SUBMISSION": 1, "NO_RECEIPT": 1})
        with self.assertRaises(StudioError) as err:
            self.call("resume-loop", self.root, self.ticket)
        self.assertEqual(err.exception.code, "UNKNOWN")
        self.assertEqual(len(self.worker.submitted), 1)
        self.assertEqual(before, self.audit())

    def test_unmatched_ack_and_invalid_receipt_are_separate(self):
        key = self.t["jobs"][0]["id"]
        side = self.folder / "status" / key
        save(side / "submitted.json", {"request": "different"})
        r = self.audit()
        self.assertFalse(r["ok"])
        self.assertEqual(r["units"][0]["code"], "ACK")
        save(side / "submitted.json", {"request": "loop-" + key}, replace=True)
        (self.folder / f"{key}.mp4").write_bytes(b"interrupted")
        self.assertEqual(self.audit()["units"][0]["evidence"], "MEDIA_PENDING")
        with self.assertRaises(StudioError):
            self.call("resume-loop", self.root, self.ticket)
        save(self.folder / (key + ".json"), {"state": "READY"})
        self.assertEqual(self.audit()["units"][0]["code"], "RECEIPT")

    def test_wrong_status_and_orphan_never_prevent_other_evidence(self):
        j, k = self.t["jobs"]
        save(self.folder / "status" / j["id"] / "intent.json", {"job": receipt_base(self.t, k)})
        (self.folder / (k["id"] + ".mp4")).write_bytes(b"pending")
        report = self.audit()
        self.assertEqual(report["counts"], {"INVALID": 1, "ORPHAN_MEDIA": 1})
        self.assertEqual(report["units"][0]["code"], "INTENT")
        self.assertFalse(report["submitted"] or report["settled"])

    def test_non_simulation_branch_rejected_without_generation(self):
        # An in-memory stub avoids creating any H3 ticket.
        from unittest.mock import Mock

        db = Mock()
        db.ticket.return_value = {"backend": "h3"}
        self.assertRaises(StudioError, resume_loop, db, "nonexistent")
        db.task.assert_not_called()

    def test_return_inspection_does_not_commit_even_cancelled_results(self):
        run_packet(
            Path(self.pack["folder"]),
            self.pack["digest"],
            self.root / "inbox",
            self.worker,
            session_start=1,
            clock=lambda: 2001,
        )
        with Ledger(self.f) as db:
            seq = db.events_count()
            status = inspect_return(db, self.ticket, self.folder)
            self.assertEqual(len(status["receivable"]), 2)
            self.assertEqual(status["state"], "RECEIVABLE")
            self.assertEqual(seq, db.events_count())
            response = resume_loop(db, self.ticket)
            self.assertEqual(response["submitted"], 0)
            self.assertEqual(set(response["states"].values()), {"CANCELLED"})
            self.assertEqual(inspect_return(db, self.ticket, self.folder)["counts"], {"SETTLED": 2})

    @unittest.skipUnless(HAS_MEDIA, "Needs FFmpeg")
    def test_resume_acked_request_without_new_submission(self):
        collect = self.worker.collect

        def crash(req, job, path, budget):
            if job["unit"] == "S002":
                raise ConnectionError("after ack")
            return collect(req, job, path, budget)

        self.worker.collect = crash
        with self.assertRaises(ConnectionError):
            self.run_packet()
        result = self.audit()
        self.assertEqual(result["counts"], {"RECEIPT": 1, "ACKNOWLEDGED": 1})
        self.assertEqual(len(result["receivable"]), 1)
        with Ledger(self.f) as db:
            accept = receive(db, self.ticket, self.folder)
            self.assertEqual(list(accept["states"].values()), ["READY", "AWAITING"])
        self.assertEqual(self.audit()["counts"], {"SETTLED": 1, "ACKNOWLEDGED": 1})
        completed = self.call("resume-loop", self.root, self.ticket)
        self.assertTrue(completed["ok"])
        self.assertEqual(completed["submitted"], 0)
        self.assertEqual(self.audit()["state"], "SETTLED")
        with Ledger(self.f) as db:
            before = db.usage("loop")
            self.assertFalse(resume_loop(db, self.ticket)["resumed"])
            self.assertEqual(before, db.usage("loop"))
            self.assertEqual(db.usage("h3")["jobs"], 0)

    def test_tamper_is_not_accepted_as_a_new_packet(self):
        p = Path(self.pack["folder"]) / "packet.json"
        broken = read_json(p)
        broken["plan"]["project"] = "other"
        save(p, broken, replace=True)
        with self.assertRaises(StudioError) as ex:
            self.call("resume-loop", self.root, self.ticket)
        self.assertEqual(ex.exception.code, "PACKET")
        self.assertFalse(self.folder.exists())
