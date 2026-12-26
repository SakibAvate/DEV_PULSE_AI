"""A single local GitHub dashboard session with atomic, account-scoped refreshes."""
from contextlib import closing
from datetime import UTC, datetime
import json
import sqlite3
from threading import Event, RLock, Thread
from time import monotonic

from .github_auth import AuthError
from .github_report import QUESTIONS, answer, build_report


def save(path, uid, stamp, records):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS snapshots(
            account INTEGER, repo INTEGER, stamp TEXT, events TEXT, PRIMARY KEY(account,repo))""")
        db.executemany("INSERT OR REPLACE INTO snapshots VALUES(?,?,?,?)",
                       [(uid, key, stamp, json.dumps(events, allow_nan=False))
                        for key, events in records.items()])


def load(path, uid, stamp, keys):
    with closing(sqlite3.connect(path)) as db, db:
        rows = db.execute("SELECT repo,events FROM snapshots WHERE account=? AND stamp=?", (uid, stamp))
        records = {k: json.loads(data) for k, data in rows if k in keys}
        if set(records) != set(keys):
            raise ValueError("Snapshot changed. Refresh the selected repositories.")
        return records


class Session:
    def __init__(self, source, path, adapter=None):
        self.source, self.path, self.adapter = source, path, adapter
        self.lock = RLock()
        self.stopped = Event()
        self.catalog = source.discover()
        self.selected = []
        self.stamp = self.error = self.progress = ""
        self.auto = False
        self.completed_at = None
        self.worker = None

    def status(self):
        with self.lock:
            return dict(login=self.source.login, demo=self.source.demo, repos=list(self.catalog.values()),
                        selected=self.selected, stamp=self.stamp, error=self.error, progress=self.progress,
                        auto=self.auto, questions=QUESTIONS, qwen=bool(self.adapter))

    def start(self, keys, auto):
        with self.lock:
            if self.progress:
                raise ValueError("A refresh is already running.")
            if (type(auto) is not bool or not isinstance(keys, list) or not 1 <= len(keys) <= 20 or
                    any(type(k) is not int or k not in self.catalog for k in keys) or len(set(keys)) != len(keys)):
                raise ValueError("Select 1 to 20 repositories from this account.")
            self.progress, self.error = "Starting refresh", ""
            self.auto = auto
            self.worker = Thread(target=self.refresh, args=(keys.copy(),), daemon=True)
            self.worker.start()

    def refresh(self, keys):
        now = datetime.now(UTC)
        stamp = now.isoformat()
        records = {}
        try:
            for index, key in enumerate(keys, 1):
                if self.stopped.is_set():
                    return
                with self.lock:
                    self.progress = f"Reading repository {index} of {len(keys)}"
                records[key] = self.source.snapshot(self.catalog[key], now)
            with self.lock:
                if not self.stopped.is_set():
                    save(self.path, self.source.uid, stamp, records)
                    self.stamp, self.selected = stamp, keys
                    self.completed_at = monotonic()
        except Exception as exc:
            with self.lock:
                self.auto = False
                self.error = str(exc) if isinstance(exc, AuthError) else "Refresh failed. Check permissions and storage."
        finally:
            with self.lock:
                self.progress = ""

    def refresh_if_due(self, interval=1800):
        with self.lock:
            if (self.auto and self.selected and not self.progress and not self.stopped.is_set()
                    and monotonic() - self.completed_at >= interval):
                self.start(self.selected, True)

    def schedule(self):
        while not self.stopped.wait(10):
            self.refresh_if_due()

    def request(self, data):
        if not isinstance(data, dict):
            raise ValueError
        if data == {"action": "status"}:
            return self.status()
        if data == {"action": "pause"}:
            with self.lock:
                self.auto = False
            return self.status()
        if set(data) == {"action", "keys", "auto"} and data["action"] == "sync":
            self.start(data["keys"], data["auto"])
            return self.status()
        if set(data) != {"action", "repo", "mine", "days", "stamp", "question"} or data["action"] != "report":
            raise ValueError
        repo, days, mine, question = (data[k] for k in ("repo", "days", "mine", "question"))
        with self.lock:
            stamp = self.stamp
            if not stamp or data["stamp"] != stamp:
                raise ValueError("The report changed. Reload the dashboard.")
            if (type(days) is not int or days not in (7, 14, 30, 90) or type(mine) is not bool or
                    type(repo) is not int or (repo and repo not in self.selected) or
                    not isinstance(question, str) or (question and question not in QUESTIONS)):
                raise ValueError
            records = load(self.path, self.source.uid, stamp, self.selected)
        report = build_report(records, stamp, days, mine, repo)
        if question:
            report["answer"] = answer(report, question, self.adapter)
        with self.lock:
            if stamp != self.stamp:
                raise ValueError("The report changed. Reload the dashboard.")
        return report
