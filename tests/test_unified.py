"""Module 7.5 offline tests. No real credentials or live repositories."""
from datetime import UTC, datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from devpulse.assistant import Adapter
from devpulse.github_auth import AuthError
from devpulse.github_dashboard import Demo
from devpulse.github_session import Session, latest
from devpulse.github_source import GitHub
from devpulse.github_vault import remember, transform, forget
from devpulse.storage import ROOT


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory(dir=ROOT))
        self.path = Path(folder) / "snapshot.sqlite3"
        self.session = Session(Demo(), self.path)

    def sync(self, history=365, delivery=True):
        self.session.request(dict(action="sync", keys=[1,2], auto=False, history=history, delivery=delivery))
        self.session.worker.join(4)
        self.assertTrue(self.session.stamp)
        self.assertFalse(self.session.error)

    def report(self, text="", **params):
        data = dict(action="chat" if text else "report", question=text, stamp=self.session.stamp,
                    repo=0, days=30, mine=True)
        return self.session.request({**data, **params})

    def test_window_limits(self):
        self.sync()
        self.assertEqual(len(self.report(days=180)["series"]), 180)
        self.assertRaises(ValueError, self.report, days=365)
        self.sync(730)
        self.assertEqual(len(self.report(days=365)["series"]), 365)
        self.assertRaises(ValueError, self.session.start, [1], False, 900, True)
        self.assertRaises(ValueError, self.session.start, [1], False, 180, "true")

    def test_saved_snapshot_does_not_auto_resume(self):
        self.sync()
        expected = self.report()
        self.assertIsNone(latest(self.path, 999, self.session.catalog))
        self.assertIsNone(latest(self.path, 1, {1: {}}))
        self.session = Session(Demo(), self.path)
        self.assertFalse(self.session.stamp)
        self.session.request({"action":"restore"})
        self.assertFalse(self.session.auto)
        self.assertEqual(self.report(), expected)
        self.assertRaises(ValueError, self.session.request, {"action":"restore"})

    def test_missing_delivery_not_zero(self):
        self.sync(180, False)
        data = self.report()
        self.assertIsNone(data["current"]["runs"])
        self.assertEqual(data["delivery"]["deployments"]["missing"], 2)
        self.assertIn("unavailable", self.report("How many deployments failed?")["text"])

    def test_partial_delivery(self):
        self.sync()
        self.session.delivery["1"]["runs"] = None
        self.assertIsNone(self.report()["current"]["runs"])
        self.assertIsNotNone(self.report(repo=2)["current"]["runs"])
        self.assertEqual(self.report()["delivery"], self.report(mine=False)["delivery"])

    def test_model_sees_only_approved_aggregates(self):
        self.sync()
        provider = Mock()
        provider.complete.return_value = '{"operation":"compare_commits"}'
        self.session.adapter = Adapter(provider)
        result = self.report("Why did commits change for sample/studio @private-name?")
        self.assertIn("cannot establish", result["text"])
        self.assertIn("Qwen", result["mode"])
        prompt = provider.complete.call_args.args[0]
        self.assertEqual(prompt["question"], "Compare Commits")
        self.assertEqual(prompt["facts"][0]["metric"], "commits")
        for word in ("sample", "studio", "demo-developer", "private-name", "login"):
            self.assertNotIn(word, json.dumps(prompt))
        self.report("Which repository has the most commits?")
        self.report("Median first review time?")
        self.report("How many commits over 90 days?")
        self.assertRaises(ValueError, self.report, "github_pat_" + "x"*45)
        self.assertEqual(provider.complete.call_count, 1)

    def test_question_scope_and_ranking(self):
        self.sync()
        self.assertEqual(self.report("Which repo had the most commits?", repo=2)["leaders"], [2])
        self.assertEqual(self.report("How many PRs merged?")["facts"][0]["metric"], "merged")
        self.assertIn("all contributors", self.report("How many workflows failed?")["text"])
        self.assertEqual(self.report("Commits and pull requests?")["facts"], [])
        self.assertRaises(ValueError, self.report, "Commits?", stamp="stale")

    def test_alert_evidence_and_readiness(self):
        self.sync()
        r = self.report()
        self.assertTrue(any(a["view"] == "deployments" for a in r["alerts"]))
        self.assertEqual(len(r["pulls"]), r["current"]["pulls"])
        self.assertEqual(len(r["reviews"]), r["current"]["reviews"])
        for row in r["breakdown"]:
            c = row["coverage"]
            self.assertEqual(c["ready"], not any(c["needed"].values()))

    def test_optional_api_strips_private_fields(self):
        source = GitHub.__new__(GitHub)
        row = dict(id=42, created_at="2026-12-10T00:00:00Z", name="private-name", conclusion="timed_out")
        source.get = Mock(side_effect=[{"workflow_runs":[row]}, [row], [{"state":"success","description":"secret"}]])
        data = source.delivery({"name":"sample/app"}, datetime(2026,12,15,tzinfo=UTC), 365)
        self.assertEqual(data["runs"], [{"state":"failure", "day":"2026-12-10"}])
        self.assertEqual(data["deployments"], [{"state":"success", "day":"2026-12-10"}])
        self.assertEqual(source.get.call_args.args[0], "/repos/sample/app/deployments/42/statuses?per_page=1")

    def test_optional_api_permission_error(self):
        source = GitHub.__new__(GitHub)
        source.get = Mock(side_effect=[AuthError("denied"), []])
        data = source.delivery({"name":"sample/app"}, datetime(2026,12,15,tzinfo=UTC), 365)
        self.assertEqual(data, {"runs":None,"deployments":[]})

    @unittest.skipUnless(os.name=="nt", "Windows DPAPI")
    def test_current_user_encryption_and_removal(self):
        path = self.path.with_suffix(".dpapi")
        sample = "dummy-value-for-unit-test"
        remember(sample, path)
        self.assertNotIn(sample.encode(), path.read_bytes())
        self.assertEqual(transform(path.read_bytes(), decrypt=True), sample.encode())
        self.assertRaises(AuthError, transform, b"broken", decrypt=True)
        with patch("devpulse.github_vault.VAULT",path), patch("builtins.input",side_effect=["","REMOVE"]):
            forget()
            self.assertTrue(path.exists())
            forget()
            self.assertFalse(path.exists())
