"""A single local GitHub dashboard session with atomic, account-scoped refreshes."""
from contextlib import closing
from datetime import UTC, datetime
import json
import sqlite3
from threading import Event, RLock, Thread
from time import monotonic

from .github_auth import AuthError
from .github_report import QUESTIONS, answer, build_report
from .github_views import enrich, chat_answer
from .briefing import brief, weekly_request


def save(path, uid, stamp, records, history=180, delivery=None):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS snapshots(
            account INTEGER, repo INTEGER, stamp TEXT, events TEXT, PRIMARY KEY(account,repo))""")
        db.execute("""CREATE TABLE IF NOT EXISTS sync_options(
            account INTEGER PRIMARY KEY, stamp TEXT, history INTEGER, delivery TEXT)""")
        db.execute("INSERT OR REPLACE INTO sync_options VALUES(?,?,?,?)",
                   (uid, stamp, history, json.dumps(delivery, allow_nan=False)))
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


def latest(path, uid, catalog):
    if not path.exists():
        return None
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='snapshots'").fetchone():
            return None
        rows = db.execute("""SELECT repo, stamp FROM snapshots WHERE account=? AND stamp=(
            SELECT max(stamp) FROM snapshots WHERE account=?)""", (uid, uid)).fetchall()
        if not rows or any(k not in catalog for k, _ in rows):
            return None
        stamp = rows[0][1]
        history, delivery = 180, None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='sync_options'").fetchone():
            options = db.execute("SELECT history,delivery FROM sync_options WHERE account=? AND stamp=?",
                                 (uid, stamp)).fetchone()
            if options:
                history, raw = options
                delivery = json.loads(raw)
        return stamp, [k for k, _ in rows], history, delivery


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
        self.history, self.delivery = 180, None
        self.saved = latest(path, source.uid, self.catalog)

    def status(self):
        with self.lock:
            return dict(login=self.source.login, demo=self.source.demo, repos=list(self.catalog.values()),
                        selected=self.selected, stamp=self.stamp, error=self.error, progress=self.progress,
                        auto=self.auto, questions=QUESTIONS, qwen=bool(self.adapter), unified=True,
                        history=self.history, delivery=self.delivery is not None, briefing=True,
                        saved=self.saved[0] if self.saved and not self.stamp else None)

    def start(self, keys, auto, history=None, delivery=None):
        with self.lock:
            history = self.history if history is None else history
            delivery = self.delivery is not None if delivery is None else delivery
            if type(history) is not int or history not in (180, 365, 730) or type(delivery) is not bool:
                raise ValueError
            if self.progress:
                raise ValueError("A refresh is already running.")
            if (type(auto) is not bool or not isinstance(keys, list) or not 1 <= len(keys) <= 20 or
                    any(type(k) is not int or k not in self.catalog for k in keys) or len(set(keys)) != len(keys)):
                raise ValueError("Select 1 to 20 repositories from this account.")
            self.progress, self.error = "Starting refresh", ""
            self.auto = auto
            self.worker = Thread(target=self.refresh, args=(keys.copy(),history,delivery), daemon=True)
            self.worker.start()

    def refresh(self, keys, history, include_delivery):
        now = datetime.now(UTC)
        stamp = now.isoformat()
        records = {}
        delivery = {} if include_delivery else None
        try:
            for index, key in enumerate(keys, 1):
                if self.stopped.is_set():
                    return
                with self.lock:
                    self.progress = f"Reading repository {index} of {len(keys)}"
                records[key] = self.source.snapshot(self.catalog[key], now, history)
                if include_delivery:
                    delivery[str(key)] = self.source.delivery(self.catalog[key], now, history)
            with self.lock:
                if not self.stopped.is_set():
                    save(self.path, self.source.uid, stamp, records, history, delivery)
                    self.stamp, self.selected = stamp, keys
                    self.history, self.delivery, self.saved = history, delivery, None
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
        if data == {"action": "restore"}:
            with self.lock:
                if self.progress or self.stamp or not self.saved:
                    raise ValueError
                self.stamp, self.selected, self.history, self.delivery = self.saved
                self.saved = None
                return self.status()
        if data == {"action": "pause"}:
            with self.lock:
                self.auto = False
            return self.status()
        if set(data) in ({"action", "keys", "auto"}, {"action","keys","auto","history","delivery"}) and data["action"] == "sync":
            self.start(data["keys"], data["auto"], data.get("history"), data.get("delivery"))
            return self.status()
        fields = {"action", "repo", "mine", "days", "stamp", "question"}
        detailed_api = data.get("action") == "brief"
        if detailed_api:
            fields.add("style")
        if set(data) != fields or data["action"] not in ("report","chat","brief"):
            raise ValueError
        chat = data["action"] in ("chat","brief")
        repo, days, mine, question = (data[k] for k in ("repo", "days", "mine", "question"))
        with self.lock:
            stamp = self.stamp
            if not stamp or data["stamp"] != stamp:
                raise ValueError("The report changed. Reload the dashboard.")
            history, delivery = self.history, self.delivery
            if (type(days) is not int or days not in (7, 14, 30, 90, 180, 365) or days*2 > history or type(mine) is not bool or
                    type(repo) is not int or (repo and repo not in self.selected) or
                    not isinstance(question, str) or (not chat and question and question not in QUESTIONS)):
                raise ValueError
            records = load(self.path, self.source.uid, stamp, self.selected)
        weekly = detailed_api and weekly_request(question)
        report = build_report(records, stamp, 7 if weekly else days, mine, repo, complete=weekly)
        enrich(report, records, delivery, history)
        if detailed_api:
            report = brief(report, question, data["style"], self.adapter, weekly)
            report["demo"] = self.source.demo
        elif chat:
            report = chat_answer(report, question, self.adapter)
        elif question:
            report["answer"] = answer(report, question, self.adapter)
        with self.lock:
            if stamp != self.stamp:
                raise ValueError("The report changed. Reload the dashboard.")
        return report
