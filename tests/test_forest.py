"""Exercise forecast replay and comparisons without fitting a model."""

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

from devpulse.ml import forest as f
from devpulse.storage import ROOT


class ForestTests(unittest.TestCase):
    def test_branch_equality_and_local_child_offsets(self):
        arrays = dict(roots=[0, 3], left=[1, -1, -1, 1, -1, -1], right=[2, -1, -1, 2, -1, -1],
                      feature=[0, -2, -2, 1, -2, -2], threshold=[1, 0, 0, 2, 0, 0],
                      values=[[0], [3], [4], [0], [6], [9]], target_scale=[2])
        arrays = {k: np.array(v) for k, v in arrays.items()}
        np.testing.assert_array_equal(f.predict(arrays, [[1, 2], [2, 3], [1, 4]]), [[9], [13], [12]])
        with self.assertRaises(ValueError):
            f.predict(arrays, [[float("nan"), 2]])

    def test_target_units_round_trip(self):
        rows = pd.DataFrame({k: [2, 12, 20] for k in f.v1.LABELS})
        rows["weekly_scale"] = [1., 2., 4.]
        y, std = f.targets(rows)
        np.testing.assert_allclose(y.std(axis=0), 1.)
        np.testing.assert_allclose(y * std * rows[["weekly_scale"]].to_numpy(), rows[f.v1.LABELS])

    def test_existing_run_blocks_training(self):
        with TemporaryDirectory(dir=ROOT) as tmp, patch.object(f, "RUN", Path(tmp)), \
                patch.object(f, "fit_once") as fit:
            with self.assertRaises(FileExistsError):
                f.run("train-once")
            fit.assert_not_called()


@unittest.skipUnless((f.RUN / "metrics.csv").exists(), "Local forest absent")
class SavedForestTests(unittest.TestCase):
    def test_same_baseline_rows_and_target_order(self):
        rows = pd.read_csv(f.RUN / "predictions.csv")
        saved = np.load(f.RUN / "reference.npy", allow_pickle=False)
        self.assertEqual(saved.shape, (1070, 4))
        np.testing.assert_allclose(rows.forest, saved.T.ravel(), rtol=1e-12)
        self.assertEqual(rows.metric.tolist(), np.repeat(f.v1.METRICS, len(saved)).tolist())
        keys = ["split", "seed", "repo", "day", "metric"]
        self.assertFalse(rows.duplicated(keys).any())
        prior = pd.concat([pd.read_csv(f.c.RUN / name) for name in ("predictions.csv", "replication.csv")])
        old = rows[rows.split.isin(prior.split.unique())].drop(columns="forest")
        pd.testing.assert_frame_equal(old.set_index(keys).sort_index(), prior.set_index(keys).sort_index(),
                                      rtol=1e-12, atol=1e-9)

    def test_holdout_and_scores(self):
        rows = pd.read_csv(f.RUN / "predictions.csv")
        new = rows[rows.split.str.startswith("new_")]
        self.assertEqual(len(new), 1800)
        self.assertTrue(set(new.seed).isdisjoint(rows[~rows.index.isin(new.index)].seed))
        meta = json.loads((f.RUN / "model.json").read_bytes())
        self.assertEqual(meta["training_rows"], 3340)
        self.assertNotIn(meta["training_seed"], set(new.seed))
        self.assertTrue((new.day > meta["train_end"]).all())
        self.assertEqual(new.groupby(["seed", "repo"]).day.nunique().unique().tolist(), [9])
        for score in pd.read_csv(f.RUN / "metrics.csv").itertuples():
            part = new if score.split == "combined_new" else rows[rows.split == score.split]
            part = part[part.metric == score.metric]
            error = part.actual - part[score.method]
            self.assertEqual(len(part), score.count)
            self.assertAlmostEqual(error.abs().mean(), score.mae)
            self.assertAlmostEqual(np.sqrt((error ** 2).mean()), score.rmse)
            self.assertAlmostEqual(100 * error.abs().sum() / part.actual.sum(), score.wape_pct)
