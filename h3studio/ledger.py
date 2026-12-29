"""One local writer. Immutable takes, monotonically recorded actions and explicit heads."""

from __future__ import annotations

import contextlib
import json
import sqlite3

from . import __version__
from .film import Film
from .util import canonical, digest, exclusive, inside, loads, now, require, uid

TABLES = """
CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS versions(revision TEXT PRIMARY KEY, created TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets(
 id TEXT PRIMARY KEY, backend TEXT NOT NULL, revision TEXT NOT NULL REFERENCES versions,
 approved TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
 ticket TEXT PRIMARY KEY REFERENCES tickets, through_s REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(
 id TEXT PRIMARY KEY, ticket TEXT NOT NULL REFERENCES tickets, backend TEXT NOT NULL,
 unit TEXT NOT NULL, source_key TEXT NOT NULL, state TEXT NOT NULL, spec TEXT NOT NULL,
 started TEXT NOT NULL, ended TEXT, cost REAL, report TEXT, reason TEXT,
 path TEXT UNIQUE, checksum TEXT);
CREATE INDEX IF NOT EXISTS task_idx ON tasks(backend,unit,source_key,state);
CREATE TABLE IF NOT EXISTS heads(backend TEXT NOT NULL, unit TEXT NOT NULL, task TEXT NOT NULL REFERENCES tasks,
 PRIMARY KEY(backend,unit));
CREATE TABLE IF NOT EXISTS exports(
 id TEXT PRIMARY KEY, backend TEXT NOT NULL, state TEXT NOT NULL, revision TEXT NOT NULL REFERENCES versions,
 created TEXT NOT NULL, folder TEXT UNIQUE NOT NULL, record TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, created TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL);
PRAGMA user_version=2;
"""
PENDING = ("QUEUED", "RUNNING", "AWAITING", "UNKNOWN")
DONE = ("FAILED", "REJECTED", "READY", "LOST", "CANCELLED")


def pack(x):
    return canonical(x).decode()


class Ledger:
    def __init__(self, film: Film):
        self.film = film
        self.root = film.root
        self.base = inside(self.root, ".h3")
        self.db = None

    def __enter__(self):
        self._stack = contextlib.ExitStack()
        try:
            self._stack.enter_context(exclusive(inside(self.root, ".h3/write.lock")))
            self.db = sqlite3.connect(inside(self.root, ".h3/ledger.sqlite3"), timeout=2)
            self._stack.callback(self.db.close)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA journal_mode=DELETE")
            require(
                self.db.execute("PRAGMA user_version").fetchone()[0] in (0, 2),
                "DB_VERSION",
                "工程数据库版本不受支持",
            )
            self.db.executescript(TABLES)
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO meta VALUES('project',?)", (self.film.id,))
                require(
                    self.db.execute("SELECT value FROM meta WHERE name='project'").fetchone()[0]
                    == self.film.id,
                    "PROJECT_ID",
                    "不能更改已有项目的 id。请另建工程",
                )
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO versions VALUES(?,?,?)",
                    (self.film.revision, now(), pack(self.film.data)),
                )
                if cur.rowcount:
                    self.event("revision", {"revision": self.film.revision, "engine": __version__})
                # Only local simulation can be declared lost solely on reacquiring the writer lock.
                for row in self.rows(
                    "SELECT id FROM tasks WHERE state='RUNNING' AND backend IN ('sim','local')"
                ):
                    self._finish(row["id"], "FAILED", reason="Local process interrupted")
                for row in self.rows(
                    "SELECT id FROM tasks WHERE state='QUEUED' AND backend IN ('sim','local')"
                ):
                    self._finish(
                        row["id"], "CANCELLED", reason="Interrupted before local processing", cost=0
                    )
            return self
        except BaseException:
            self._stack.close()
            raise

    def __exit__(self, *exc):
        self._stack.close()

    def rows(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args)]

    def event(self, action, payload):
        self.db.execute(
            "INSERT INTO events(created,action,payload) VALUES(?,?,?)", (now(), action, pack(payload))
        )

    def log(self, limit=50):
        return [
            dict(r, payload=loads(r["payload"]))
            for r in self.rows("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (limit,))
        ]

    def revision(self, key):
        rows = self.rows("SELECT body FROM versions WHERE revision=?", (key,))
        require(rows, "UNKNOWN_REVISION", f"未记录此剧本版本 {key}")
        return loads(rows[0]["body"])

    def task(self, task_id):
        rows = self.rows("SELECT * FROM tasks WHERE id=?", (task_id,))
        require(rows, "NO_TASK", f"找不到拍摄记录 {task_id}")
        row = rows[0]
        row["spec"] = loads(row["spec"])
        if row["report"]:
            row["report"] = loads(row["report"])
        return row

    def heads(self, backend):
        return {
            r["unit"]: r["task"] for r in self.rows("SELECT * FROM heads WHERE backend=?", (backend,))
        }

    def events_count(self):
        return self.db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]

    def ticket(self, key):
        rows = self.rows("SELECT body FROM tickets WHERE id=?", (key,))
        require(rows, "NO_TICKET", f"未知批次 {key}")
        return loads(rows[0]["body"])

    def usage(self, backend="h3"):
        result = {"observed_s": 0.0, "reserved_s": 0, "uncertain_s": 0, "jobs": 0, "counts": {}}
        for r in self.rows("SELECT state,cost,spec FROM tasks WHERE backend=?", (backend,)):
            state = r["state"]
            result["counts"][state] = result["counts"].get(state, 0) + 1
            result["jobs"] += 1
            if state in PENDING:
                result["reserved_s"] += loads(r["spec"])["estimate_s"]
            elif state == "LOST" or (state == "FAILED" and r["cost"] is None):
                result["uncertain_s"] += loads(r["spec"])["estimate_s"]
            elif r["cost"] is not None:
                result["observed_s"] += r["cost"]
        result["observed_s"] = round(result["observed_s"], 3)
        if backend in ("h3", "loop"):
            result.update(self.budget_basis(backend))
        return result

    def observe_session(self, ticket, elapsed):
        """Receipts carry cumulative time including setup. Partial imports cannot double-count it."""
        with self.db:
            self._session(ticket, elapsed)

    def _session(self, ticket, elapsed):
        self.db.execute(
            "INSERT INTO sessions VALUES(?,?) ON CONFLICT(ticket) DO UPDATE SET through_s=max(through_s,excluded.through_s)",
            (ticket, elapsed),
        )

    def budget_basis(self, backend):
        rate = self.film.policy.get("cu_per_hour")
        elapsed = 0.0
        units = 0.0
        held = 0
        for row in self.rows(
            """SELECT q.body,s.through_s,sum(coalesce(t.cost,0)) job_s,
               max(t.state IN ('LOST','AWAITING','UNKNOWN')) uncertain,
               max(t.state!='CANCELLED') used
               FROM tickets q JOIN tasks t ON q.id=t.ticket
               LEFT JOIN sessions s ON q.id=s.ticket WHERE q.backend=? GROUP BY q.id""",
            (backend,),
        ):
            quote = loads(row["body"])["estimate"]
            observed = max(row["job_s"], row["through_s"] or 0)
            if row["uncertain"]:
                # A second order cannot spend the same remaining allowance.
                held += 1
                observed = max(observed, quote["wall_limit_s"])
            elif row["through_s"] is None and row["used"]:
                observed += max(0, quote["with_setup_s"] - quote["jobs_s"])
            elapsed += observed
            units += observed * (quote.get("cu_per_hour") or rate or 0) / 3600
        return {
            "budget_basis_s": round(elapsed, 3),
            "budget_basis_cu": round(units, 9) if rate else None,
            "held_sessions": held,
            "simulated": backend == "loop",
        }

    def reserve(self, plan):
        """All work is durably reserved before an external side effect."""
        ticket = uid("b")
        data = {**plan, "ticket": ticket}
        require(plan["jobs"], "EMPTY", "没有需要提交的任务")
        require(plan["epoch"] == self.events_count(), "PLAN_CHANGED", "任务记录已变化，请重新规划")
        with self.db:
            self.db.execute(
                "INSERT INTO tickets VALUES(?,?,?,?,?,?)",
                (ticket, plan["backend"], plan["revision"], plan["approval"], pack(data), now()),
            )
            for job in plan["jobs"]:
                state = "QUEUED" if plan["backend"] in ("sim", "local") else "AWAITING"
                self.db.execute(
                    "INSERT INTO tasks(id,ticket,backend,unit,source_key,state,spec,started) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        job["id"],
                        ticket,
                        plan["backend"],
                        job["unit"],
                        job["key"],
                        state,
                        pack(job),
                        now(),
                    ),
                )
            self.event(
                "reserved",
                {
                    "ticket": ticket,
                    "units": [j["unit"] for j in plan["jobs"]],
                    "backend": plan["backend"],
                    "plan": plan["approval"],
                },
            )
        return data

    def start_local(self, key):
        """Record which job actually started. Interrupted queue entries consume no retries."""
        with self.db:
            changed = self.db.execute(
                "UPDATE tasks SET state='RUNNING', started=? WHERE id=? AND state='QUEUED' AND backend IN ('sim','local')",
                (now(), key),
            )
            require(changed.rowcount == 1, "NOT_QUEUED", f"无法重复启动 {key}")

    def _finish(
        self, key, state, *, path=None, checksum=None, report=None, reason="", cost=None, session_s=None
    ):
        require(state in DONE or state == "UNKNOWN", "STATE", "任务状态无效")
        row = self.task(key)
        require(row["state"] in PENDING, "TERMINAL", f"任务 {key} 已结束，拒绝重复结算")
        if session_s is not None:
            self._session(row["ticket"], session_s)
        require(row["state"] != "QUEUED" or state == "CANCELLED", "NOT_STARTED", f"任务 {key} 尚未启动")
        if state == "READY":
            require(
                path and checksum and report and report.get("verdict") == "PASS",
                "UNVERIFIED",
                "缺乏技术验收证据",
            )
        self.db.execute(
            """UPDATE tasks SET state=?,ended=?,path=?,checksum=?,report=?,reason=?,cost=?
                           WHERE id=?""",
            (state, now(), path, checksum, pack(report), reason, cost, key),
        )
        if state == "READY":
            # A retake is a candidate. Existing choices survive all failures and rerenders.
            self.db.execute(
                "INSERT OR IGNORE INTO heads VALUES(?,?,?)", (row["backend"], row["unit"], key)
            )
        self.event(
            "task", {"id": key, "unit": row["unit"], "state": state, "reason": reason, "seconds": cost}
        )

    def finish(self, *args, **kwargs):
        with self.db:
            self._finish(*args, **kwargs)

    def abandon(self, key, explanation):
        row = self.task(key)
        require(
            row["state"] in ("UNKNOWN", "AWAITING") and explanation.strip(),
            "RECONCILE",
            "只允许对核对后仍无回执的任务说明原因并记入风险用量",
        )
        self.finish(key, "LOST", reason=explanation)

    def select(self, key, why):
        row = self.task(key)
        require(row["state"] == "READY", "NOT_READY", f"{key} 未通过技术检查")
        prior = self.heads(row["backend"]).get(row["unit"])
        if prior != key:
            with self.db:
                self.db.execute(
                    "INSERT OR REPLACE INTO heads VALUES(?,?,?)", (row["backend"], row["unit"], key)
                )
                self.event(
                    "choose",
                    {
                        "backend": row["backend"],
                        "unit": row["unit"],
                        "from": prior,
                        "to": key,
                        "why": why,
                    },
                )
        return prior

    def verified_path(self, row):
        if row["state"] == "READY" and row["path"]:
            path = inside(self.root, row["path"])
            if path.is_file() and path.stat().st_size > 0 and digest(path) == row["checksum"]:
                return path
        return None

    def record_export(self, backend, record):
        with self.db:
            self.db.execute(
                "INSERT INTO exports VALUES(?,?,?,?,?,?,?)",
                (
                    record["id"],
                    backend,
                    record["state"],
                    record["revision"],
                    now(),
                    record["folder"],
                    pack(record),
                ),
            )
            self.event("export", {"id": record["id"], "state": record["state"], "backend": backend})

    def post_current(self, record, cache=None):
        """A shot can still be current while its voice, score or timing file changed in place."""
        if "post_inputs" not in record:
            return False
        checked = cache if cache is not None else {}
        for rel, expected in record["post_inputs"].items():
            if rel not in checked:
                path = inside(self.root, rel)
                checked[rel] = digest(path) if path.is_file() else None
            if checked[rel] != expected:
                return False
        return True

    def export(self, key):
        rows = self.rows("SELECT record FROM exports WHERE id=?", (key,))
        require(rows, "NO_EXPORT", f"未知导出 {key}")
        return json.loads(rows[0]["record"])
