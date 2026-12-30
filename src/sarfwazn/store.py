"""SQLite store: snapshots, plans, jobs, audit log. No money, no PII:
plans store corridor/amounts/constraints only, never recipient names
or account details -- SarfWazn advises, it does not transmit."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots(
  id INTEGER PRIMARY KEY, name TEXT, period TEXT, n_offers INTEGER,
  fingerprint TEXT, created REAL);
CREATE TABLE IF NOT EXISTS offers(
  snapshot_id INTEGER, corridor TEXT, period TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS idx_offers ON offers(snapshot_id, corridor);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, kind TEXT, payload TEXT, status TEXT,
  result TEXT, created REAL, finished REAL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, action TEXT, detail TEXT, created REAL);
"""


class Store:
    def __init__(self, path="sarfwazn.db"):
        # 0.5.0: one connection shared by server/worker threads; every
        # use is serialised through this lock. Unserialised, 10 worker
        # threads produced 88 finish audits for 30 jobs plus sqlite
        # InterfaceError/SystemError (docs/job-integrity.json).
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def audit(self, action, detail=""):
        with self.lock:
            self._audit_locked(action, detail)

    def _audit_locked(self, action, detail=""):
        self.db.execute("INSERT INTO audit(action,detail,created) VALUES(?,?,?)",
                        (action, detail, time.time()))
        self.db.commit()

    def add_snapshot(self, name, offers) -> int:
        with self.lock:
            return self._add_snapshot_locked(name, offers)

    def _add_snapshot_locked(self, name, offers) -> int:
        # 0.7.0: a snapshot is one period; pre-0.7.0 a mixed-period
        # panel was stored under offers[0].period, mislabelling every
        # other period's rows as that snapshot's prices.
        from .ingest import require_single_period, validate_offer
        period = require_single_period(offers, f"snapshot {name!r}") or ""
        for o in offers:
            validate_offer(o, f"offer {o.firm!r} {o.corridor}")
        fingerprint = hashlib.sha256(
            json.dumps([o.to_dict() for o in offers], sort_keys=True).encode()
        ).hexdigest()[:16]
        cur = self.db.execute(
            "INSERT INTO snapshots(name,period,n_offers,fingerprint,created)"
            " VALUES(?,?,?,?,?)",
            (name, period, len(offers), fingerprint, time.time()))
        sid = cur.lastrowid
        self.db.executemany(
            "INSERT INTO offers(snapshot_id,corridor,period,payload) VALUES(?,?,?,?)",
            [(sid, o.corridor, o.period, json.dumps({
                f: getattr(o, f) for f in
                ("period", "source_code", "source_name", "dest_code", "dest_name",
                 "firm", "firm_type", "pickup_method", "payment_instrument",
                 "speed", "coverage", "fee200", "fee500", "margin",
                 "total_pct_200", "total_pct_500", "margin500")}))
            for o in offers])
        self.db.commit()
        self._audit_locked("snapshot.add", f"{name} offers={len(offers)} fp={fingerprint}")
        return sid

    def list_snapshots(self):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM snapshots ORDER BY id DESC")]

    def offers(self, snapshot_id=None, corridor=None):
        with self.lock:
            return self._offers_locked(snapshot_id, corridor)

    def _offers_locked(self, snapshot_id=None, corridor=None):
        from .domain import Offer
        if snapshot_id is None:
            row = self.db.execute(
                "SELECT id FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
            if row is None:
                return []
            snapshot_id = row["id"]
        query = "SELECT payload FROM offers WHERE snapshot_id=?"
        args = [snapshot_id]
        if corridor:
            query += " AND corridor=?"
            args.append(corridor)
        return [Offer(**json.loads(r["payload"]))
                for r in self.db.execute(query, args)]

    def enqueue(self, kind, payload) -> int:
        with self.lock:
            cur = self.db.execute(
            "INSERT INTO jobs(kind,payload,status,created) VALUES(?,?,?,?)",
                (kind, json.dumps(payload), "queued", time.time()))
            self.db.commit()
            return cur.lastrowid

    def next_job(self):
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM jobs WHERE status='queued' "
                "ORDER BY id LIMIT 1").fetchone()
            return dict(row) if row else None

    def claim_job(self, job_id=None):
        """Atomically claim one queued job (0.5.0).

        With job_id, claims exactly that job; without, the oldest
        queued. The UPDATE ... WHERE status='queued' guard plus the
        store lock means two workers can never execute the same job:
        the loser sees rowcount 0 and gets None. Pre-0.5.0 workers
        selected-then-ran with no claim, so concurrent workers
        duplicated execution (88 finishes / 30 jobs measured).
        """
        with self.lock:
            if job_id is None:
                row = self.db.execute(
                    "SELECT id FROM jobs WHERE status='queued' "
                    "ORDER BY id LIMIT 1").fetchone()
                if row is None:
                    return None
                job_id = row["id"]
            cur = self.db.execute(
                "UPDATE jobs SET status='running' "
                "WHERE id=? AND status='queued'", (job_id,))
            self.db.commit()
            if cur.rowcount != 1:
                return None
            row = self.db.execute("SELECT * FROM jobs WHERE id=?",
                                  (job_id,)).fetchone()
            return dict(row) if row else None

    def finish_job(self, job_id, result, status="done"):
        with self.lock:
            self._finish_job_locked(job_id, result, status)

    def _finish_job_locked(self, job_id, result, status="done"):
        self.db.execute(
            "UPDATE jobs SET status=?, result=?, finished=? WHERE id=?",
            (status, json.dumps(result, ensure_ascii=False), time.time(), job_id))
        self.db.commit()
        self._audit_locked("job.finish", f"id={job_id} status={status}")

    def job(self, job_id):
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    def list_jobs(self, limit=20):
        # 0.9.0: limit=-1 meant "all rows" in SQLite and a huge
        # limit read the whole jobs table; cap the page by name.
        from .request import MAX_LIST_LIMIT, whole_number
        limit = whole_number("limit", limit, minimum=1,
                             maximum=MAX_LIST_LIMIT)
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))]
