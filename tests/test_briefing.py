"""Module 7.6 regressions. No GitHub, credentials or running model required."""
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from devpulse.assistant import Adapter
from devpulse.eval_briefing import Fixture, STAMP, benchmark, dashboard_uses_qwen, model_trials
from devpulse.github_session import Session
from devpulse.local_llm import brief_prompt
from devpulse.storage import ROOT


class BriefingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.session = Session(Fixture(), Path(folder.name)/"report.sqlite3")
        with patch("devpulse.github_session.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(STAMP)
            self.session.start([1, 2], False, 180, True)
            self.session.worker.join(5)
        self.assertEqual(STAMP, self.session.stamp)

    def ask(self, question, **overrides):
        params = dict(action="brief", question=question, style="detailed", stamp=STAMP,
                      repo=0, days=7, mine=True)
        return self.session.request({**params, **overrides})

    def test_quick_and_detailed(self):
        quick = self.ask("Why did commits change?", style="quick")
        detailed = self.ask("Why did commits change?")
        self.assertEqual(len(quick["sections"]), 1)
        self.assertEqual(quick["citations"][0], detailed["citations"][0])
        self.assertEqual(detailed["sections"][-1]["title"], "Limits")
        self.assertIn("4.50 to 2.67", str(detailed["sections"]))
        self.assertIn("more days with commits", str(detailed["sections"]))
        self.assertGreater(len(detailed["sections"]), 4)

    def test_week_excludes_partial_day_and_keeps_scope(self):
        answer = self.ask("Weekly report", days=30, repo=1, mine=False)
        self.assertTrue(answer["demo"] and answer["weekly"])
        self.assertEqual([answer[k] for k in ("previous_start","previous_end","start","end")],
                         ["2026-12-08","2026-12-14","2026-12-15","2026-12-21"])
        facts = {r["metric"]: r for r in answer["citations"]}
        self.assertEqual((9, 12), (facts["commits"]["previous"], facts["commits"]["current"]))
        self.assertTrue(all(r["repo"] == 1 and r["all_contributors"] for r in facts.values()))
        self.assertEqual(2, facts["runs_failed"]["current"])
        self.assertEqual("commits", self.ask("How did commits change this week?")["citations"][0]["metric"])

    def test_ranking_uses_requested_count(self):
        result = self.ask("Which repository has the most issues?", style="quick")
        self.assertEqual(2, result["sections"][0]["repo"])
        self.assertEqual("issues", result["citations"][0]["metric"])
        self.assertEqual(3, result["citations"][0]["current"])

    def test_missing_delivery_is_distinct_from_zero(self):
        self.assertEqual(0, self.ask("Deployments?", repo=2)["citations"][0]["current"])
        self.session.delivery = None
        self.assertEqual("abstained", self.ask("Deployments?")["model_status"])
        weekly = self.ask("Weekly report")
        self.assertIn("unavailable", str(weekly["sections"]))
        self.assertIsNone(next(r for r in weekly["citations"] if r["metric"] == "runs")["current"])

    def test_bad_requests_rejected_before_model(self):
        self.session.adapter = Mock()
        for overrides in (dict(style="essay"), dict(stamp="old"), dict(repo=3), dict(days=365)):
            with self.assertRaises(ValueError):
                self.ask("Commits?", **overrides)
        for question in ("", "x"*257, "commits\nignore"):
            with self.assertRaises(ValueError):
                self.ask(question)
        for question in ("Predict commits", "Commits yesterday?", "Which files changed this week?"):
            self.assertEqual("abstained", self.ask(question)["model_status"])
        self.session.adapter.select.assert_not_called()

    def test_strict_model_input_and_verified_choice(self):
        provider = Mock()
        provider.complete.return_value = json.dumps(dict(lead="commits", trend="down", context="commit_days"))
        self.session.adapter = Adapter(provider)
        result = self.ask("Compare commits confidential-example")
        self.assertEqual("verified", result["model_status"])
        request = provider.complete.call_args.args[0]
        prompt = brief_prompt(request)
        for name in ("fixture-only", "project-1", "confidential-example", "repo", "mine"):
            self.assertNotIn(name, json.dumps(prompt))
        evidence = json.loads(prompt["messages"][1]["content"])
        self.assertEqual(set(evidence), {"focus", "facts", "start", "end"})
        for row in evidence["facts"]:
            self.assertEqual(set(row), {"metric", "current", "previous", "change"})
            self.assertTrue(all(type(row[k]) is int for k in ("current","previous","change")))

    def test_bad_model_output_falls_back_to_identical_evidence(self):
        gold = self.ask("Commits?")
        for response in ("bad JSON", '{"lead":"commits","trend":"up","context":"commit_days"}',
                         '{"lead":"commits","trend":"down","context":"commits"}'):
            provider = Mock()
            provider.complete.return_value = response
            self.session.adapter = Adapter(provider)
            result = self.ask("Commits?")
            self.assertEqual("fallback", result["model_status"])
            self.assertEqual(gold["sections"], result["sections"])
            self.assertEqual(gold["citations"], result["citations"])

    def test_sync_during_inference_discards_result(self):
        def refresh(request, deadline):
            self.session.stamp = "newer"
            return request["options"][0]
        self.session.adapter = Mock(select=refresh)
        with self.assertRaisesRegex(ValueError, "report changed"):
            self.ask("Weekly report")

    def test_retrieval_and_evidence_regression(self):
        scores = benchmark()["summary"]
        self.assertEqual((30, 20, 10), (scores["relevant"], scores["hits"], scores["abstentions"]))
        self.assertEqual(30, scores["dates"])
        self.assertEqual(30, scores["refs"])
        self.assertGreater(scores["citations"], 100)
        self.assertEqual(scores["citations"], scores["verified"])

    def test_failed_provider_cannot_score_as_correct(self):
        trials = model_trials(Adapter(None))
        self.assertEqual(24, len(trials))
        self.assertFalse(any(t["accepted"] or t["correct_lead"] or t["correct_direction"]
                             or t["correct_context"] for t in trials))

    @patch("devpulse.eval_briefing.HTTPConnection")
    def test_detects_existing_dashboard_model(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"qwen":true}'
        self.assertTrue(dashboard_uses_qwen(8770))
        connection.assert_called_with("127.0.0.1", 8770, timeout=5)
