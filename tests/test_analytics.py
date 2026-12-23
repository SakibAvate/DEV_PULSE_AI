import sqlite3
import unittest

from devpulse.analytics import report
from devpulse.storage import SCHEMA


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA + """
            INSERT INTO dataset VALUES (1, 1, 0, '2025-01-01', '2025-12-31');
            INSERT INTO repositories VALUES (1, 'api', 'Go'), (2, 'app', 'Swift'), (3, 'idle', 'Python');
            INSERT INTO contributors VALUES (1, 'Ana'), (2, 'Kai');
            INSERT INTO commits VALUES
                (1, 1, 1, '2025-12-17T23:59:59Z', 5, 5),
                (2, 1, 1, '2025-12-18T00:00:00Z', 10, 4),
                (3, 1, 1, '2025-12-24T23:59:59Z', 11, 3),
                (4, 2, 2, '2025-12-25T00:00:00Z', 15, 1),
                (5, 1, 1, '2025-12-31T23:59:59Z', 4, 2),
                (6, 1, 1, '2026-01-01T00:00:00Z', 12, 1);
            INSERT INTO pull_requests VALUES
                (1, 1, 1, 'One', '2025-12-24T23:00:00Z', 'merged', '2025-12-25T03:00:00Z'),
                (2, 2, 1, 'Two', '2025-12-25T12:00:00Z', 'merged', '2025-12-26T03:00:00Z'),
                (3, 1, 1, 'Three', '2025-12-24T12:00:00Z', 'closed', '2025-12-26T12:00:00Z'),
                (4, 1, 1, 'Four', '2025-12-31T05:00:00Z', 'open', NULL);
            INSERT INTO reviews VALUES
                (1, 1, 2, '2025-12-25T00:00:00Z'), (2, 1, 2, '2025-12-25T02:59:00Z'),
                (3, 2, 2, '2025-12-25T16:00:00Z'), (4, 3, 2, '2025-12-24T12:20:00Z'),
                (5, 3, 2, '2025-12-25T15:00:00Z');
            INSERT INTO deployments VALUES
                (1, 1, '2025-12-25T06:00:00Z', 'success'),
                (2, 2, '2025-12-26T08:00:00Z', 'failed');
        """)

    def test_midnight_boundaries(self):
        data = report(self.db, days=7)
        self.assertEqual(data["start"], "2025-12-25")
        self.assertEqual(len(data["series"]), 7)
        self.assertEqual([d["commits"] for d in data["series"]], [1, 0, 0, 0, 0, 0, 1])
        self.assertEqual(data["current"]["additions"], 19)
        self.assertEqual(data["previous"]["additions"], 21)
        self.assertEqual(data["current"]["merged"], 2)
        self.assertEqual(data["current"]["successful"], 1)
        self.assertEqual(data["current"]["failed"], 1)

    def test_first_review_only_and_exact_bucket_edges(self):
        data = report(self.db, days=7)
        self.assertEqual(data["current"]["reviewed"], 2)
        self.assertEqual(data["current"]["review_minutes"], 150)
        self.assertEqual(data["previous"]["review_minutes"], 20)
        self.assertEqual(data["review_bands"], [0, 1, 1, 0, 0])
        self.assertEqual([r["pr"] for r in report(self.db, "reviews", 7)["rows"]], [2, 1])

    def test_repository_filter_and_empty_data(self):
        api = report(self.db, days=7, repo="api")
        self.assertEqual(api["current"]["review_minutes"], 60)
        self.assertEqual(api["current"]["commits"], 1)
        self.assertEqual(api["current"]["failed"], 0)
        self.assertEqual(len(api["breakdown"]), 1)
        self.assertEqual(report(self.db, "deployments", 7, "app")["rows"][0]["status"], "failed")
        idle = report(self.db, days=7, repo="idle")
        self.assertIsNone(idle["current"]["review_minutes"])
        self.assertEqual(idle["current"]["deployments"], 0)
        self.assertEqual(len(idle["series"]), 7)
