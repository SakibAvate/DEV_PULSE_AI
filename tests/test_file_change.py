"""Test file classifier inputs, ranking and saved results. Never train in tests."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if find_spec("sklearn") is None:
    raise unittest.SkipTest("Optional ML environment absent")

import numpy as np
import pandas as pd

from devpulse.ml import file_change as fc
from devpulse.storage import ROOT


class FileChangeTests(unittest.TestCase):
    def test_history_excludes_future_touches_and_unseen_files(self):
        dates = pd.date_range("2026-01-01", periods=100).strftime("%Y-%m-%d")
        commits = pd.DataFrame({"commit_id": range(100), "day": dates, "repo": "a"})
        changes = pd.DataFrame({"commit_id": [0, 6, 48, 83, 90], "path": "known"})
        frame = pd.DataFrame({"day": [dates[83]], "repo": "a", "path": "known",
                              "touches_7d": 1, fc.LABEL: 1})
        result = fc.enrich(frame, commits, changes)
        self.assertAlmostEqual(result.touch_rate_84d.iloc[0], 4/84)
        self.assertAlmostEqual(result.weekly_hit_rate.iloc[0], 3/12)
        changed = fc.enrich(frame.assign(y_changed_7d=0), commits, changes.iloc[:-1])
        pd.testing.assert_frame_equal(result.drop(columns=fc.LABEL), changed.drop(columns=fc.LABEL))
        changes.loc[4, "path"] = "future"
        with self.assertRaisesRegex(ValueError, "observed"):
            fc.enrich(frame.assign(path="future"), commits, changes)

    def test_ties_are_independent_of_order_and_outcomes(self):
        rows = pd.DataFrame({"seed": [1, 1, 2, 2], "repo": "a", "day": "2026-01-01",
                             "score": [.6, .6, .7, .5], "tie": ["b", "a", "b", "a"],
                             fc.LABEL: [0, 1, 0, 1]})
        ranked = fc.ranking(rows, "score")
        self.assertEqual(ranked.tolist(), [2, 1, 1, 2])
        rows[fc.LABEL] = 1 - rows[fc.LABEL]
        pd.testing.assert_series_equal(ranked, fc.ranking(rows.iloc[::-1], "score").sort_index())

    def test_binary_metrics_and_allowlist(self):
        scores = fc.binary([1, 1, 1, 0, 0], [1, 1, 0, 0, 0])
        self.assertEqual(scores["precision"], 1)
        self.assertAlmostEqual(scores["recall"], 2/3)
        self.assertAlmostEqual(scores["f1"], .8)
        self.assertTrue(set(fc.FEATURES).isdisjoint({fc.LABEL, "repo", "path", "day", "seed",
                                                     "split", "label_end", "rank"}))

    def test_existing_folder_blocks_refit(self):
        with TemporaryDirectory(dir=ROOT) as tmp, patch.object(fc, "RUN", Path(tmp)), \
                patch.object(fc, "fit_once") as fit:
            with self.assertRaises(FileExistsError):
                fc.run("train-once")
            fit.assert_not_called()


@unittest.skipUnless((fc.RUN / "metrics.json").exists(), "Local file classifier absent")
class FileChangeResults(unittest.TestCase):
    def test_held_out_decisions(self):
        rows = pd.read_csv(fc.RUN / "predictions.csv", converters={"probability": float})
        scores = json.loads((fc.RUN / "metrics.json").read_bytes())
        design = json.loads((fc.RUN / "model.json").read_bytes())
        self.assertEqual(design["training_rows"], 26382)
        self.assertTrue(rows.day.min() > design["last_training_outcome"])
        self.assertEqual(set(rows.split), {"test", "validation", "additional"})
        self.assertEqual(set(rows[rows.split == "additional"].seed), set(fc.EXTRA))
        self.assertTrue(rows.probability.between(0, 1).all())
        np.testing.assert_array_equal(rows.probability >= .5, rows.predicted)
        self.assertEqual(scores["test"]["positives"], 4112)
        self.assertEqual(scores["test"]["rankings"], 125)
        reference = np.load(fc.RUN / "reference.npy", allow_pickle=False)
        np.testing.assert_allclose(np.sort(reference[:, 1]), np.sort(rows.probability))
        for _, dates in rows[rows.split == "additional"].groupby("seed"):
            cutoffs = pd.Series(pd.to_datetime(dates.day.unique())).sort_values()
            self.assertEqual(len(cutoffs), 3)
            self.assertTrue(cutoffs.diff().dropna().dt.days.eq(7).all())
        for split, part in rows.groupby("split"):
            expected = scores[split]["methods"]["forest"]
            self.assertAlmostEqual((part.predicted == part[fc.LABEL]).mean(), expected["accuracy"])
            groups = part.groupby(fc.GROUP)
            self.assertTrue(groups.probability.apply(lambda p: p.is_monotonic_decreasing).all())
            np.testing.assert_array_equal(part.forest_rank, groups.cumcount() + 1)
            for k in (5, 10):
                self.assertAlmostEqual(groups.head(k)[fc.LABEL].mean(), expected[f"p_at_{k}"])
        html = (fc.RUN / "report.html").read_text(encoding="utf-8")
        self.assertIn(f"{scores['test']['methods']['forest']['p_at_5']:.2%}", html)
        self.assertIn(rows[rows.split == "test"].label_end.max(), html)
