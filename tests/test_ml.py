import io
import json
import sqlite3
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devpulse.ml import __main__ as cli
from devpulse.storage import ROOT, open_readonly

if find_spec("pandas") is None:
    raise unittest.SkipTest("Optional ML environment is absent")

import pandas as pd

from devpulse.ml import pipeline
from devpulse.ml.features import (INPUTS, TARGETS, activity_features, anomaly_features,
                                  calendar, daily_counts, file_features)


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.dates = calendar("2026-01-01", "2026-04-10")  # 100 complete days
        self.daily = self.dates.assign(commits=1, additions=range(100), deletions=2,
                                       churn=range(2, 102), contributors=1)

    def test_activity_windows_and_future_exclusion(self):
        original = activity_features(self.daily)
        self.assertEqual(original.index.min(), 29)
        self.assertEqual(original.groupby("split").size().to_dict(),
                         {"train": 34, "validation": 8, "test": 8})
        self.assertEqual(original.loc[62, "label_end"], self.dates.day[69])
        self.assertEqual(original.loc[34, "additions_mean_7d"], 31)
        self.assertEqual(original.loc[34, "y_additions_7d"], sum(range(35, 42)))
        self.daily.loc[35:, ["additions", "churn"]] += 100
        changed = activity_features(self.daily)
        inputs = list(INPUTS["activity"])
        pd.testing.assert_frame_equal(original.loc[:34, inputs], changed.loc[:34, inputs])
        self.assertEqual(changed.loc[34, "y_churn_7d"] - original.loc[34, "y_churn_7d"], 700)

    def test_zero_activity_and_distinct_contributors(self):
        commits = pd.DataFrame({"day": [self.dates.day[1]] * 2, "author": [3, 3],
                                "commit_id": [1, 2], "additions": [1, 4], "deletions": [2, 1]})
        daily = daily_counts(commits, self.dates)
        self.assertEqual(len(daily), 100)
        self.assertEqual(daily.commits.sum(), 2)
        self.assertEqual(daily.contributors[1], 1)
        self.assertEqual(daily.churn[1], 8)
        self.assertEqual(daily.churn[0], 0)

    def test_baselines_exclude_today_and_injections_stay_held_out(self):
        frame = anomaly_features(self.daily)
        self.assertEqual(frame.additions_mean_7d.iloc[0], 26)
        self.assertEqual(frame.additions_mean_30d.iloc[0], 14.5)
        injected = frame[frame.y_injected == 1]
        self.assertEqual(set(injected.split), {"validation", "test"})
        self.assertEqual(set(injected.scenario), {"burst", "large_diff", "quiet"})
        for case in injected.itertuples():
            original = frame[(frame.day == case.day) & (frame.scenario == "original")].iloc[0]
            self.assertEqual(case.churn_mean_7d, original.churn_mean_7d)
            self.assertNotEqual(case.churn, original.churn)

    def test_files_are_unknown_until_first_touch(self):
        changes = pd.DataFrame({"path": ["a"] * 4, "author": [1, 1, 2, 3],
                                "commit_id": [1, 2, 3, 4], "churn": [2, 1, 5, 6],
                                "day": self.dates.day.iloc[[31, 32, 32, 40]].tolist()})
        frame = file_features(changes, self.dates).set_index("day")
        self.assertEqual(frame.index.min(), self.dates.day[31])
        self.assertEqual(frame.loc[self.dates.day[32], "y_changed_7d"], 0)
        row = frame.loc[self.dates.day[33]]
        self.assertEqual(row.y_changed_7d, 1)
        self.assertEqual(row.authors_30d, 2)
        self.assertEqual(row.touches_7d, 3)
        self.assertEqual(row.churn_7d, 8)
        self.assertEqual(row.days_since_change, 1)

    def test_input_allowlists(self):
        for name, inputs in INPUTS.items():
            self.assertTrue(set(inputs).isdisjoint(TARGETS[name]))
            self.assertTrue(set(inputs).isdisjoint(
                ["day", "path", "repo", "split", "label_end", "scenario", "author", "commit_id"]))


class SnapshotTests(unittest.TestCase):
    def test_snapshot_reproducibility_integrity_and_no_overwrite(self):
        end = date(2026, 12, 22)
        with TemporaryDirectory(dir=ROOT) as tmp:
            folder = Path(tmp)
            path, info = pipeline.snapshot(8421, end, create=True, directory=folder)
            self.assertEqual(info["source"], "synthetic")
            self.assertEqual(info["rows"]["daily"], 1050)
            self.assertEqual(info["partitions"]["train"]["injected"], 0)
            self.assertEqual(json.loads(path.with_suffix(".json").read_text())["rows"], info["rows"])
            with closing(open_readonly(path)) as db:
                self.assertEqual(db.execute("""
                    SELECT count(*) FROM commits c LEFT JOIN (
                        SELECT commit_id, sum(additions) a, sum(deletions) d
                        FROM file_changes GROUP BY commit_id
                    ) f USING(commit_id) WHERE a IS NULL OR a != c.additions OR d != c.deletions
                """).fetchone()[0], 0)
            tables = pipeline.build(8421, end)
            with patch.object(pipeline, "build", return_value=tables):
                self.assertEqual(pipeline.snapshot(8421, end, directory=folder), (path, info))
                with closing(sqlite3.connect(path)) as db:
                    db.execute("UPDATE activity SET commits=9999 WHERE rowid=1")
                    db.commit()
                before = path.read_bytes()
                with self.assertRaisesRegex(ValueError, "Stored activity"):
                    pipeline.snapshot(8421, end, create=True, directory=folder)
                self.assertEqual(path.read_bytes(), before)
                activity = tables["activity"]
                correct_end = activity.loc[0, "label_end"]
                activity.loc[0, "label_end"] = end.isoformat()
                with self.assertRaisesRegex(ValueError, "cross-partition"):
                    pipeline.validate(tables, end)
                activity.loc[0, "label_end"] = correct_end
                tables["file_changes"].loc[0, "additions"] += 1
                with self.assertRaisesRegex(ValueError, "line counts"):
                    pipeline.validate(tables, end)

    def test_coverage_excludes_incomplete_day(self):
        def collect(db, root, tips, first):
            db.executescript("""
                CREATE TABLE events(oid TEXT, stamp TEXT);
                CREATE TABLE changes(oid TEXT);
                INSERT INTO events VALUES ('a','2026-01-01T03:00:00Z'),('b','2026-01-02T00:00:00Z');
                INSERT INTO changes VALUES ('a'), ('b');
            """)
        with patch.object(cli, "references", return_value=("", {}, {})), \
                patch.object(cli, "collect", collect), redirect_stdout(io.StringIO()) as output:
            cli.coverage(date(2026, 1, 2))
        self.assertIn("Commits: 1/500", output.getvalue())
        self.assertIn("File changes: 1.", output.getvalue())
