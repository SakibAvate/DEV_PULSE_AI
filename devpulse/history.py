"""Repository-scoped local alert history, separate from the sample database."""

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime

from .storage import ROOT, open_readonly


class AlertHistory:
    def __init__(self, root, path=ROOT / "data" / "alerts.sqlite3"):
        self.repo = os.path.normcase(str(root.resolve()))
        self.path = path

    @contextmanager
    def connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""
                CREATE TABLE IF NOT EXISTS git_alerts (
                    id INTEGER PRIMARY KEY,
                    repo TEXT NOT NULL,
                    event_key TEXT NOT NULL,
                    day TEXT NOT NULL,
                    detected TEXT NOT NULL,
                    details TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'open'
                        CHECK(state IN ('open','acknowledged','dismissed')),
                    changed TEXT,
                    UNIQUE(repo, event_key)
                )""")
            yield db

    def record(self, findings):
        detected = datetime.now(UTC).isoformat(timespec="seconds")
        with self.connection() as db:
            # A repeat scan can update the calculation, but never undo a review decision.
            db.executemany("""
                INSERT INTO git_alerts(repo, event_key, day, detected, details)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(repo, event_key) DO UPDATE SET details=excluded.details
                WHERE git_alerts.details != excluded.details
            """, ((self.repo, f["key"], f["day"], detected, json.dumps(f, separators=(",", ":")))
                  for f in findings))

    def list(self, active):
        with self.connection() as db:
            rows = db.execute("""
                SELECT id, event_key, day, detected, state, changed,
                       json_extract(details, '$.kind') kind, json_extract(details, '$.checks') checks,
                       json_extract(details, '$.evidence[0].subject') subject
                FROM git_alerts WHERE repo=?
                ORDER BY day DESC, json_extract(details, '$.evidence[0].stamp') DESC, id DESC
            """, (self.repo,))
            return [{**dict(r), "checks": json.loads(r["checks"]),
                     "active": r["event_key"] in active} for r in rows]

    def evidence(self, alert_id):
        if not self.path.is_file():
            raise LookupError("Unknown alert.")
        with closing(open_readonly(self.path)) as db:
            row = db.execute("SELECT details FROM git_alerts WHERE repo=? AND id=?",
                             (self.repo, alert_id)).fetchone()
            if row is None:
                raise LookupError("Unknown alert.")
            return json.loads(row[0])

    def review(self, alert_id, state):
        if state not in ("open", "acknowledged", "dismissed"):
            raise ValueError("Unknown review state.")
        with self.connection() as db:
            cursor = db.execute("""
                UPDATE git_alerts SET state=?, changed=? WHERE repo=? AND id=?
            """, (state, datetime.now(UTC).isoformat(timespec="microseconds"), self.repo, alert_id))
            if not cursor.rowcount:
                raise LookupError("Unknown alert.")
