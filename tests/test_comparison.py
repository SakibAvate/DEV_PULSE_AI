"""No fitting in tests. Check dates, input isolation and saved predictions."""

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

from devpulse.ml import comparison as c
from devpulse.ml import history as h
from devpulse.storage import ROOT


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daily = h.simulate(h.SEEDS[0])
        cls.frame = h.engineer(cls.daily)

    def test_generation_is_reproducible(self):
        pd.testing.assert_frame_equal(self.daily, h.simulate(h.SEEDS[0]))
        self.assertTrue((self.daily.contributors <= self.daily.commits).all())
        self.assertTrue((self.daily.churn == self.daily.additions + self.daily.deletions).all())

    def test_future_does_not_change_any_input(self):
        altered = self.daily.copy()
        altered.loc[altered.day > str(h.TRAIN_END), ["commits", "additions"]] += 100
        modified = h.engineer(altered)
        inputs = [col for col in self.frame if col.startswith("x_")] + ["weekly_scale"]
        earlier = self.frame.day <= str(h.TRAIN_END)
        pd.testing.assert_frame_equal(self.frame.loc[earlier, inputs], modified.loc[earlier, inputs])
        boundary = self.frame.day == str(h.TRAIN_END)
        self.assertTrue((modified.y_commits_7d[boundary] - self.frame.y_commits_7d[boundary] == 700).all())

    def test_training_and_rolling_cutoffs(self):
        rows = h.partition(self.frame, h.SEEDS[0])
        self.assertEqual(rows.loc[rows.split == "train", "label_end"].max(), str(h.TRAIN_END))
        for split, start, end in (("validation", h.TRAIN_END, h.VALID_END),
                                  ("fresh", h.VALID_END, c.v1.END)):
            for _, group in rows[rows.split == split].groupby("repo"):
                self.assertEqual(len(group), 9)
                self.assertEqual(group.day.iloc[0], str(start))
                self.assertEqual(group.label_end.iloc[-1], str(end))
                self.assertEqual(group.day.tolist()[1:], group.label_end.tolist()[:-1])
        for seed in h.SEEDS[1:]:
            self.assertEqual(set(h.partition(self.frame, seed).split), {"fresh"})

    def test_trailing_scale_and_forward_totals(self):
        row = self.frame.iloc[-1]
        series = self.daily[self.daily.repo == row.repo]
        recent = series[series.day <= row.day].tail(56)
        self.assertAlmostEqual(row.weekly_scale, recent.commits.sum() / 8)
        self.assertAlmostEqual(row.x_commits_cycle, recent.commits.iloc[-28:-21].sum() / row.weekly_scale)
        self.assertEqual(row.y_commits_7d, series.tail(7).commits.sum())

    def test_existing_model_blocks_fit(self):
        with TemporaryDirectory(dir=ROOT) as tmp, patch.object(c, "RUN", Path(tmp)), \
                patch.object(c, "fit_once") as fit:
            with self.assertRaises(FileExistsError):
                c.run("train-once")
            fit.assert_not_called()


@unittest.skipUnless((c.RUN / "metrics.csv").exists(), "Local comparison artifacts absent")
class ComparisonTests(unittest.TestCase):
    def test_baseline_identical_and_all_errors_reproducible(self):
        c.frozen_baseline()
        previous = pd.read_csv(c.v1.OUTPUT / "predictions.csv")
        rows = pd.read_csv(c.RUN / "predictions.csv")
        original = rows[rows.split == "original"]
        keys = ["day", "repo", "metric", "label_end"]
        methods = ["actual", "ridge", "monthly_rate", "prior_week"]
        pd.testing.assert_frame_equal(original.set_index(keys)[methods].sort_index(),
                                      previous[previous.split == "test"].set_index(keys)[methods].sort_index(),
                                      rtol=1e-12, atol=1e-9)
        repeat = pd.read_csv(c.RUN / "replication.csv")
        self.assertEqual(set(repeat.seed), set(range(8422, 8427)))
        self.assertEqual(len(repeat), 900)
        self.assertEqual(set(repeat.day), set(rows[rows.split == "fresh"].day))
        rows = pd.concat([rows, repeat], ignore_index=True)
        for item in pd.read_csv(c.RUN / "all_metrics.csv").itertuples():
            subset = rows[(rows.split == item.split) & (rows.metric == item.metric)]
            self.assertEqual(len(subset), item.count)
            errors = (subset[item.method] - subset.actual).abs()
            self.assertAlmostEqual(errors.mean(), item.mae)
            self.assertAlmostEqual(errors.sum() * 100 / subset.actual.sum(), item.wape_pct)

    def test_candidate_scaling_and_inputs(self):
        model = json.loads((c.RUN / "model.json").read_bytes())
        self.assertTrue(all(name.startswith("x_") for name in model["features"]))
        frame = h.partition(h.engineer(h.simulate(h.SEEDS[0])), h.SEEDS[0])
        train = frame.loc[frame.split == "train", model["features"]]
        np.testing.assert_allclose(train.mean(), model["mean"], atol=1e-12)
        std = train.std(ddof=0)
        np.testing.assert_allclose(std.where(std >= 1e-10, 1), model["std"], atol=1e-12)
