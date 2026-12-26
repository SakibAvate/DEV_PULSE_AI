"""Synthetic API responses only. No network except the local HTTP boundary test."""
from contextlib import closing
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from devpulse.assistant import Adapter
from devpulse.github_auth import AuthError, EmptyHistory
from devpulse.github_dashboard import Demo
from devpulse.github_report import build_report, readiness
from devpulse.github_session import Session, load
from devpulse.github_source import GitHub
from devpulse.server import LocalServer, RequestHandler
from devpulse.storage import ROOT

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)
REPO = dict(id=5, private=True, full_name="sample/backend", language="Python")


class SourceTests(unittest.TestCase):
    def setUp(self):
        with patch("devpulse.github_source.identity", return_value=("sample", 25)):
            self.source = GitHub("fake")
        self.source.get = Mock(return_value=[REPO])
        self.repo = self.source.discover()[5]
        self.source.get.reset_mock()

    def test_pagination_and_public_private(self):
        self.source.get.side_effect = [[dict(REPO, id=i+1) for i in range(100)],
                                       [dict(REPO, id=101, private=False, language=None)]]
        catalog = self.source.discover()
        self.assertEqual(len(catalog), 101)
        self.assertTrue(catalog[5]["private"])
        self.assertFalse(catalog[101]["private"])
        self.assertIn("page=2", self.source.get.call_args.args[0])

    def test_invalid_path_and_changed_identity(self):
        self.source.get.return_value = [dict(REPO, full_name="owner/../bad")]
        self.assertRaises(ValueError, self.source.discover)
        self.source.get.return_value = dict(REPO, id=6)
        self.assertRaises(AuthError, self.source.snapshot, self.repo, NOW)

    def test_history_dates_identity_deduplication_and_wait(self):
        created = "2026-12-21T10:00:00Z"
        actor = {"id": 25, "login": "private-name"}
        commit = dict(sha="abc", author=actor, commit=dict(message="secret", committer=dict(date=created)))
        item = dict(id=9, number=1, user=actor, created_at=created, title="secret")
        review = dict(id=12, user=actor, submitted_at=created, state="COMMENTED", body="private")
        self.source.get.side_effect = [
            REPO, [commit, commit, dict(commit, sha="def", author=None)],
            [dict(item, merged_at=created), dict(item, created_at="2025-01-01T12:00:00Z")],
            [review, dict(review, id=13, user={"id": 8}, submitted_at="2026-12-21T11:00:00Z"),
             dict(review, id=14, state="PENDING")],
            [dict(item, pull_request={}), dict(item, id=10, closed_at="2026-12-22T10:00:00Z")]]
        records = self.source.snapshot(self.repo, NOW)
        self.assertEqual(len(records), 6)
        self.assertNotIn("private", json.dumps(records))
        self.assertNotIn("secret", json.dumps(records))
        mine = build_report({5: records}, NOW.isoformat(), 7, True, 5)["current"]
        self.assertEqual([mine[k] for k in ("commits", "pulls", "merged", "issues", "reviews")], [1]*5)
        self.assertEqual(mine["review_minutes"], 60)
        self.assertEqual(mine["resolution_hours"], 24)
        self.assertEqual(build_report({5: records}, NOW.isoformat(), 7, False, 0)["current"]["commits"], 2)
        self.assertEqual(self.source.get.call_count, 5)

    def test_empty_repository(self):
        self.source.get.side_effect = [dict(REPO, size=0), EmptyHistory(), [], []]
        self.assertEqual(self.source.snapshot(self.repo, NOW), [])

    def test_readiness_complete_days_only(self):
        rows = [dict(kind="commits", day=(NOW.date()-timedelta(days=i%100+1)).isoformat())
                for i in range(500)]
        today = NOW.date().isoformat()
        self.assertTrue(readiness(rows, today)["ready"])
        rows[0]["day"] = today
        self.assertFalse(readiness(rows, today)["ready"])


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory(dir=ROOT))
        self.path = Path(tmp)/"local.sqlite3"
        self.session = Session(Demo(), self.path)

    def sync(self, keys=None):
        self.session.request(dict(action="sync", keys=keys or [1, 2], auto=True))
        self.session.worker.join(3)
        self.assertFalse(self.session.worker.is_alive())
        return self.session.stamp

    def report(self, **changes):
        body = dict(action="report", stamp=self.session.stamp, repo=0, mine=True, days=30, question="")
        return self.session.request({**body, **changes})

    def test_refresh_and_failure_keep_previous_snapshot(self):
        self.sync()
        first = self.report()
        with patch.object(self.session.source, "snapshot", side_effect=[[], AuthError("Denied")]):
            self.assertEqual(self.sync(), first["synced"])
        self.assertEqual(self.session.error, "Denied")
        self.assertFalse(self.session.auto)
        self.assertEqual(self.report(), first)

    def test_no_cross_account_or_prior_selection(self):
        stamp = self.sync()
        self.assertRaises(ValueError, load, self.path, 2, stamp, [1])
        self.sync([2])
        self.assertRaises(ValueError, self.report, stamp=stamp)
        self.assertRaises(ValueError, self.report, repo=1)
        self.assertNotIn(b"sample/", self.path.read_bytes())
        self.assertEqual(len(self.report()["breakdown"]), 1)

    def test_refresh_only_when_due_and_session_active(self):
        self.sync([2])
        with patch.object(self.session, "start") as start:
            self.session.refresh_if_due()
            start.assert_not_called()
            self.session.refresh_if_due(0)
            start.assert_called_once_with([2], True)
            self.session.stopped.set()
            self.session.refresh_if_due(0)
            start.assert_called_once()

    def test_input_and_scope_guards(self):
        for keys in [[], [True], [1, 1], [99], ["sample/studio"]]:
            self.assertRaises(ValueError, self.session.start, keys, True)
        self.sync()
        for changes in [dict(days=365), dict(repo=True), dict(mine=1), dict(question="private text"),
                        dict(secret=True)]:
            self.assertRaises(ValueError, self.report, **changes)
        self.session.request(dict(action="pause"))
        self.assertFalse(self.session.auto)

    def test_idempotent_update_and_daily_totals(self):
        self.sync()
        report = self.report()
        self.sync()
        self.assertEqual(report["current"], self.report()["current"])
        self.assertEqual(sum(r["count"] for r in report["series"]),
                         sum(b["count"] for b in report["breakdown"]))
        self.assertGreater(self.report(mine=False)["current"]["commits"], report["current"]["commits"])

    def test_model_payload_and_untrusted_answer(self):
        self.sync()
        provider = Mock()
        self.session.adapter = Adapter(provider)
        provider.complete.return_value = '{"operation":"compare_active"}'
        result = self.report(question="consistency")["answer"]
        self.assertIn("Qwen", result["mode"])
        prompt = provider.complete.call_args.args[0]
        self.assertEqual(set(prompt), {"source","question","stage","facts","options","topic","start","end"})
        for needle in ("sample/", "demo-developer", "repo", "login", "token"):
            self.assertNotIn(needle, json.dumps(prompt))
        provider.complete.return_value = '{"operation":"compare_active","answer":"invented"}'
        for key in ("delivery", "consistency", "volume"):
            response = self.report(question=key)["answer"]
            self.assertNotIn("invented", str(response))
            self.assertEqual(response["mode"], "Verified calculation")

    def test_snapshot_change_during_question(self):
        self.sync()
        provider = Mock()
        def update(*args, **kwargs):
            self.sync([2])
            return '{"operation":"compare_active"}'
        provider.complete.side_effect = update
        self.session.adapter = Adapter(provider)
        self.assertRaises(ValueError, self.report, question="consistency")

    def test_http_local_only(self):
        server = self.enterContext(LocalServer(("127.0.0.1", 0), RequestHandler))
        server.github = self.session
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        for headers, code in [({}, 403), ({"X-DevPulse":"github","Origin":"https://invalid.example"},403),
                              ({"X-DevPulse":"github"},200)]:
            with closing(HTTPConnection(*server.server_address, timeout=3)) as conn:
                conn.request("POST", "/api/github", '{"action":"status"}',
                             {"Content-Type":"application/json", **headers})
                with conn.getresponse() as res:
                    self.assertEqual(res.status, code)
                    self.assertEqual(res.getheader("Cache-Control"), "no-store")
                    self.assertEqual("repos" in json.loads(res.read()), code == 200)
