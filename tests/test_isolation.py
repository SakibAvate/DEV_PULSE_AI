"""Check anomaly scoring and evaluation without fitting any estimator."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if find_spec("sklearn") is None:
    raise unittest.SkipTest("Optional ML environment is absent")

import numpy as np
import pandas as pd

from devpulse.ml import isolation as iso
from devpulse.storage import ROOT


class IsolationTests(unittest.TestCase):
    def test_history_excludes_today_future_and_other_repos(self):
        dates = iso.calendar("2026-01-01", "2026-04-10")
        daily = dates.assign(repo="a", commits=2, contributors=1, additions=40, deletions=10, churn=50)
        frame = iso.anomaly_features(daily)
        original = iso.features(frame, daily)
        changed = daily.copy()
        changed.loc[changed.day >= frame.day.iloc[0], "commits"] = 200
        other = daily.assign(repo="b", commits=500)
        x = iso.features(frame.assign(scenario="ignored", y_injected=99), pd.concat([changed, other]))
        np.testing.assert_allclose(original.iloc[0], x.iloc[0])
        self.assertEqual(original.commits_vs_weekday.iloc[0], 0)
        self.assertNotIn("y_injected", x)
        self.assertNotIn("scenario", x)
        self.assertEqual(x.shape[1], 17)

    def test_cutoff_ignores_injections_and_test_days(self):
        frame = pd.DataFrame({"split": ["validation"] * 21 + ["test"] * 10,
                              "scenario": ["original"] * 20 + ["quiet"] + ["original"] * 10})
        values = np.arange(len(frame), dtype=float)
        self.assertEqual(iso.cutoff(frame, values), 18)
        values[20:] = -500
        self.assertEqual(iso.cutoff(frame, values), 18)
        values[19] = 18
        self.assertFalse(np.any(values[:20] > iso.cutoff(frame, values)))

    def test_counts_and_rates(self):
        group = pd.DataFrame({"y_injected": [0, 0, 0, 1, 1, 1, 1],
                              "scenario": ["original"] * 3 + ["burst"] * 4,
                              "flagged": [0, 0, 1, 1, 1, 1, 0]})
        result = iso.summarize(group)
        self.assertEqual([result[k] for k in ("tn", "fp", "tp", "fn")], [2, 1, 3, 1])
        self.assertAlmostEqual(result["false_positive_rate"], 1/3)
        self.assertEqual(result["f1"], .75)
        self.assertEqual(result["scenarios"]["burst"], {"detected": 3, "total": 4})

    def test_shorter_paths_are_more_anomalous(self):
        arrays = {"roots": np.array([0]), "children": np.array([[1, 2], [1, 1], [2, 2]]),
                  "feature": np.array([0, -2, -2]), "threshold": np.array([.5, -2, -2]),
                  "size": np.array([256, 1, 255])}
        scores = iso.score(arrays, [[.5], [.51]])
        self.assertGreater(scores[0], scores[1])
        np.testing.assert_array_equal(iso.correction([1, 2]), [0, 1])

    def test_protect_existing_run(self):
        with TemporaryDirectory(dir=ROOT) as tmp, patch.object(iso, "RUN", Path(tmp)), \
                patch.object(iso, "fit_once") as fit:
            with self.assertRaises(FileExistsError):
                iso.run("train-once")
            fit.assert_not_called()


@unittest.skipUnless((iso.RUN / "metrics.json").exists(), "Local Isolation Forest absent")
class SavedIsolationTests(unittest.TestCase):
    def test_saved_decisions_and_calibration(self):
        results = json.loads((iso.RUN / "metrics.json").read_bytes())
        rows = pd.read_csv(iso.RUN / "predictions.csv", converters={"score": float})
        self.assertNotIn("train", set(rows.split))
        self.assertEqual(len(rows[rows.split == "test"]), 260)
        self.assertEqual(set(rows[rows.split == "additional"].seed), set(iso.EXTRA))
        self.assertEqual(results["threshold"], iso.cutoff(rows, rows.score.to_numpy()))
        self.assertLessEqual(results["results"]["validation"]["fp"], 7)
        np.testing.assert_array_equal(rows.flagged, rows.score > results["threshold"])
        for name, group in rows.groupby("split"):
            metrics = results["results"][name]
            table = pd.crosstab(group.y_injected, group.flagged).reindex(
                index=[0, 1], columns=[False, True], fill_value=0)
            self.assertEqual(table.to_numpy().tolist(),
                             [[metrics["tn"], metrics["fp"]], [metrics["fn"], metrics["tp"]]])
        report = (iso.RUN / "report.html").read_text(encoding="utf-8")
        self.assertEqual(report.count("False alarm</td>"), results["results"]["test"]["fp"])
        self.assertEqual(report.count("<td>Missed "), results["results"]["test"]["fn"])

    def test_milder_pairs_share_original_controls(self):
        rows = pd.read_csv(iso.RUN / "predictions.csv")
        primary, milder = (rows[rows.split == s].reset_index(drop=True) for s in ("test", "milder"))
        columns = ["repo", "day", "scenario", "y_injected"]
        pd.testing.assert_frame_equal(primary[columns], milder[columns])
        mask = primary.scenario == "original"
        pd.testing.assert_series_equal(primary.loc[mask, "score"], milder.loc[mask, "score"])
        burst = primary.scenario == "burst"
        np.testing.assert_array_equal(primary.loc[burst, "commits"], 2 * milder.loc[burst, "commits"])
