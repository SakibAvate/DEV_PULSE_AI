"""Model-backed integration checks without fitting any estimators."""

import csv
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devpulse.ml import dashboard as ml
from devpulse.storage import ROOT


class PreviewTests(unittest.TestCase):
    def test_missing_assets(self):
        with TemporaryDirectory(dir=ROOT) as tmp, self.assertLogs(level="ERROR"):
            status, response = ml.report("core-api", Path(tmp))
        self.assertEqual(status, 503)
        self.assertNotIn(tmp, response["error"])

    def test_vscode_workflow(self):
        launch = json.loads((ROOT / ".vscode/launch.json").read_bytes())
        settings = next(c for c in launch["configurations"] if c["name"] == "DevPulse: Debug ML dashboard")
        self.assertEqual(settings["serverReadyAction"]["uriFormat"], "%s/?view=ml")
        self.assertEqual(settings["module"], "devpulse.server")
        self.assertNotIn("train-once", (ROOT / ".vscode/tasks.json").read_text(encoding="utf-8"))


@unittest.skipUnless(find_spec("sklearn") and all((ml.DATA / directory / "model.json").exists()
                      for _, directory in ml.MODELS.values()), "Local ML assets unavailable")
class ModelIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor, IsolationForest
        from sklearn.linear_model import Ridge
        for estimator in (RandomForestClassifier, RandomForestRegressor, IsolationForest, Ridge):
            cls.enterClassContext(patch.object(estimator, "fit", side_effect=AssertionError("Unexpected fit")))
        cls.data = ml.compute(ml.DATA)
        cls.repos = cls.data["repositories"]

    def test_five_models_and_preview(self):
        self.assertEqual(set(self.data["models"]), {"ridge", "ridge_v2", "forest", "isolation", "files"})
        self.assertEqual(len(self.repos), 5)
        self.assertTrue(self.data["synthetic"])
        self.assertEqual((self.data["start"], self.data["end"]), ("2026-12-23", "2026-12-29"))
        json.dumps(self.data, allow_nan=False)
        for repo, item in self.repos.items():
            with patch.object(ml, "compute", return_value=self.data):
                status, payload = ml.report(repo)
            self.assertEqual(status, 200)
            self.assertEqual(payload["metrics"], item["metrics"])
            self.assertEqual(payload["dates"][-1], self.data["snapshot"])
            self.assertEqual(len(payload["files"]), 48)
            probs = [r["probability"] for r in payload["files"]]
            self.assertEqual(probs, sorted(probs, reverse=True))
            for row in payload["files"]:
                self.assertEqual(len(row["history"]), 14)
                self.assertGreaterEqual(row["touches_30d"], sum(row["history"]))
            for m in payload["metrics"].values():
                self.assertEqual(m["previous"], m["actual"][-1])
                self.assertEqual(len(m["models"]), 3)
                self.assertTrue(all(v["next"] >= 0 for v in m["models"].values()))

    def test_historical_forecasts_match_saved_comparison(self):
        seen = 0
        with (ml.DATA / "forest-632/predictions.csv").open(encoding="utf8") as stream:
            for row in csv.DictReader(stream):
                if row["split"] != "original":
                    continue
                repo = self.repos[row["repo"]]
                i = repo["dates"].index(row["label_end"])
                metric = repo["metrics"][row["metric"]]
                self.assertEqual(metric["actual"][i], int(row["actual"]))
                for model, result in metric["models"].items():
                    self.assertAlmostEqual(result["series"][i], float(row[model]), delta=.00051)
                seen += 1
        self.assertEqual(seen, 500)

    def test_anomaly_replay(self):
        saved = json.loads((ml.DATA / "isolation-64/metrics.json").read_bytes())["results"]["test"]
        for repo, group in self.repos.items():
            self.assertEqual(group["detection"], saved["repositories"][repo])
            self.assertEqual(len(group["anomalies"]), 52)

    def test_file_inference_checks_last_known_week(self):
        from devpulse.ml import dashboard
        from devpulse.ml.features import calendar
        from devpulse.storage import open_readonly
        from contextlib import closing
        import pandas as pd
        cutoff = "2026-12-15"
        with closing(open_readonly(ml.DATA / ml.SNAPSHOT)) as db:
            commits = pd.read_sql_query("SELECT * FROM commits WHERE day <= ? AND repo='mobile'", db,
                                        params=(cutoff,))
            changes = pd.read_sql_query("SELECT * FROM file_changes", db)
        models, arrays = dashboard.load_models(ml.DATA)
        scored = ml.file_scores(commits, changes, calendar("2026-05-27", cutoff), models, arrays)
        reference = pd.read_csv(ml.DATA / "file-change-65/predictions.csv")
        expected = reference[(reference.split == "test") & (reference.repo == "mobile")
                             & (reference.day == cutoff)]
        self.assertEqual(len(scored), 48)
        pd.testing.assert_series_equal(scored.set_index("path").probability.sort_index(),
                                       expected.set_index("path").probability.sort_index())
