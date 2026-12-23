import sqlite3
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from devpulse.seed import DAYS, initialize
from devpulse.storage import ROOT, open_readonly


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory(dir=ROOT)
        cls.addClassCleanup(folder.cleanup)
        cls.path = Path(folder.name) / "test sample.sqlite3"
        cls.end = date(2026, 6, 30)
        cls.info = initialize(cls.path, as_of=cls.end)
        cls.db = open_readonly(cls.path)
        cls.addClassCleanup(cls.db.close)

    def test_consistency(self):
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.info["first_day"], (self.end - timedelta(days=DAYS - 1)).isoformat())
        for table, column in [("commits", "committed_at"), ("pull_requests", "opened_at"),
                              ("pull_requests", "ended_at"), ("reviews", "reviewed_at"),
                              ("deployments", "deployed_at")]:
            with self.subTest(table=table, column=column):
                first, last = self.db.execute(f"SELECT min({column}), max({column}) FROM {table}").fetchone()
                self.assertGreaterEqual(first[:10], self.info["first_day"])
                self.assertLessEqual(last[:10], self.info["last_day"])
        self.assertEqual(self.db.execute("SELECT count(DISTINCT repo_id) FROM commits").fetchone()[0], 5)
        self.assertEqual({r[0] for r in self.db.execute("SELECT DISTINCT state FROM pull_requests")},
                         {"open", "closed", "merged"})
        self.assertEqual({r[0] for r in self.db.execute("SELECT DISTINCT status FROM deployments")},
                         {"success", "failed"})

    def test_event_order_and_reviewers(self):
        self.assertIsNone(self.db.execute("""
            SELECT 1 FROM reviews r JOIN pull_requests p ON r.pr_id = p.id
            WHERE reviewed_at <= opened_at OR reviewed_at >= ended_at OR reviewer_id = author_id
        """).fetchone())
        self.assertIsNone(self.db.execute("""
            SELECT 1 FROM deployments d JOIN pull_requests p ON d.pr_id = p.id
            WHERE state != 'merged' OR deployed_at <= ended_at
        """).fetchone())
        self.assertIsNone(self.db.execute("""
            SELECT 1 FROM pull_requests p WHERE state = 'merged'
            AND NOT EXISTS (SELECT 1 FROM reviews WHERE pr_id = p.id)
        """).fetchone())

    def test_reproducible_and_idempotent(self):
        copy = self.path.with_name("copy.sqlite3")
        self.assertEqual(initialize(copy, as_of=self.end), self.info)
        self.assertEqual(self.path.read_bytes(), copy.read_bytes())
        previous = copy.stat().st_mtime_ns
        self.assertEqual(initialize(copy), self.info)
        self.assertEqual(copy.stat().st_mtime_ns, previous)
        with self.assertRaisesRegex(ValueError, "Different dataset"):
            initialize(copy, seed=7)
        with self.assertRaisesRegex(ValueError, "Different dataset"):
            initialize(copy, as_of=date(2026, 1, 1))
        self.assertEqual(self.path.read_bytes(), copy.read_bytes())

    def test_existing_files_protected(self):
        other = self.path.with_name("other.sqlite3")
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER)")
        before = other.read_bytes()
        with self.assertRaisesRegex(ValueError, "left unchanged"):
            initialize(other)
        self.assertEqual(before, other.read_bytes())
        with self.assertRaises(sqlite3.OperationalError):
            self.db.execute("DELETE FROM commits")
