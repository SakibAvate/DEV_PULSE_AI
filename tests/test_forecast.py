"""Check forecasting arithmetic and replay without training any estimator."""

import csv
import json
import math
import unittest
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devpulse.storage import ROOT, open_readonly

if find_spec("sklearn") is None:
    raise unittest.SkipTest("Optional ML environment is absent")

import numpy as np
import pandas as pd

from devpulse.ml import forecast as f


class ForecastTests(unittest.TestCase):
    def test_error_metrics(self):
        result = f.scores(np.array([1., 3.]), np.array([1., 1.]))
        self.assertEqual(result["mae"], 1)
        self.assertAlmostEqual(result["rmse"], math.sqrt(2))
        self.assertEqual(result["r2"], -1)
        self.assertEqual(result["wape_pct"], 50)
        constant = f.scores(np.zeros(2), np.ones(2))
        self.assertIsNone(constant["r2"])
        self.assertIsNone(constant["wape_pct"])

    def test_replay_uses_only_named_inputs_and_training_scale(self):
        frame = pd.DataFrame(0., index=[0], columns=f.COLUMNS + f.LABELS)
        frame["weekday"] = 5
        model = dict(features=f.COLUMNS, targets=f.LABELS, mean=np.ones(len(f.COLUMNS)),
                     scale=np.full(len(f.COLUMNS), 2.), weights=np.eye(4, len(f.COLUMNS)),
                     intercept=[0., 1., 2., 3.])
        values = f.predict(model, frame)
        np.testing.assert_allclose(values, [[2., .5, 1.5, 2.5]])
        frame[f.LABELS] = 999
        np.testing.assert_array_equal(values, f.predict(model, frame))
        with self.assertRaisesRegex(ValueError, "order"):
            f.predict(dict(model, features=f.COLUMNS[::-1]), frame)

    def test_no_default_training_or_replacement(self):
        with TemporaryDirectory(dir=ROOT) as tmp, patch.object(f, "OUTPUT", Path(tmp)), \
                patch.object(f, "train_once") as fit:
            with self.assertRaises(FileNotFoundError):
                f.run()
            with self.assertRaises(FileExistsError):
                f.run(train=True)
            fit.assert_not_called()

    @unittest.skipUnless((f.OUTPUT / "model.json").exists(), "Local Ridge artifacts absent")
    def test_saved_forecasts_against_daily_counts(self):
        model = json.loads((f.OUTPUT / "model.json").read_bytes())
        report = json.loads((f.OUTPUT / "metrics.json").read_bytes())["results"]
        with closing(open_readonly(f.DIRECTORY / model["snapshot"])) as db:
            train = pd.read_sql_query("SELECT * FROM activity WHERE split='train'", db)
            daily = pd.read_sql_query("SELECT * FROM daily ORDER BY repo, day", db)
        np.testing.assert_allclose(train[f.COLUMNS].mean(), model["mean"])
        np.testing.assert_allclose(train[f.COLUMNS].std(ddof=0), model["scale"])
        series = {repo: group.set_index("day") for repo, group in daily.groupby("repo")}
        with (f.OUTPUT / "predictions.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), (120 + 125) * 4)
        errors = {}
        for row in rows:
            split, metric = row["split"], row["metric"]
            self.assertIn(split, ("validation", "test"))
            self.assertGreater(row["day"], model["last_train_outcome"])
            daily = series[row["repo"]]
            t = daily.index.get_loc(row["day"])
            self.assertEqual(row["label_end"], daily.index[t+7])
            self.assertEqual(daily.split.iloc[t+7], split)
            counts = daily[metric]
            self.assertEqual(int(row["actual"]), counts.iloc[t+1:t+8].sum())
            self.assertEqual(int(row["prior_week"]), counts.iloc[t-6:t+1].sum())
            self.assertAlmostEqual(float(row["monthly_rate"]), counts.iloc[t-29:t+1].mean() * 7)
            errors.setdefault((split, metric), []).append(abs(float(row["ridge"]) - int(row["actual"])))
        for (split, metric), values in errors.items():
            self.assertAlmostEqual(sum(values) / len(values), report[split]["pooled"][metric]["ridge"]["mae"])
        html = (f.OUTPUT / "report.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<svg "), 40)
        self.assertEqual(html.count("<polyline "), 80)
