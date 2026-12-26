import csv
import io
import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from devpulse.live import GitError
from devpulse.server import create_server
from devpulse.storage import ROOT


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory(dir=ROOT)
        cls.addClassCleanup(folder.cleanup)
        cls.server = create_server(Path(folder.name) / "sample.db", port=0,
                                   history_path=Path(folder.name) / "history.sqlite3")
        cls.addClassCleanup(cls.server.server_close)
        thread = Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, path, status=200, method="GET", body=None, headers=None):
        host, port = self.server.server_address
        self.assertEqual(host, "127.0.0.1")
        conn = HTTPConnection(host, port, timeout=5)
        try:
            conn.request(method, path, body, headers or {})
            response = conn.getresponse()
            self.assertEqual(response.status, status)
            return response.read()
        finally:
            conn.close()

    def test_totals_match_detail(self):
        for days, repo in [(7, "all"), (14, "mobile"), (30, "web-app"), (90, "all")]:
            with self.subTest(days=days, repo=repo):
                query = f"?days={days}&repo={repo}"
                data = json.loads(self.request("/api/overview" + query))
                self.assertTrue(data["synthetic"])
                self.assertEqual(len(data["series"]), days)
                for metric in ["commits", "merged", "reviewed", "deployments", "failed"]:
                    for rows in [data["series"], data["breakdown"]]:
                        self.assertEqual(data["current"][metric], sum(row[metric] for row in rows))
                for view, key in [("reviews", "reviewed"), ("deployments", "deployments")]:
                    rows = json.loads(self.request("/api/" + view + query))["rows"]
                    self.assertEqual(len(rows), data["current"][key])
                    self.assertTrue(all(repo == "all" or r["repo"] == repo for r in rows))
                self.assertEqual(sum(data["review_bands"]), data["current"]["reviewed"])

    def test_invalid_filters_routes_and_methods(self):
        for query in ["days=365", "days=-1", "repo=unknown", "repo=", "days=7&days=7", "bad=1"]:
            self.assertIn("error", json.loads(self.request("/api/overview?" + query, 400)))
        self.request("/data/devpulse.sqlite3", 404)
        self.request("/api/overview", 501, "POST")
        self.assertEqual(self.request("/api/overview", method="HEAD"), b"")

    def test_dashboard_assets(self):
        home = self.request("/?days=7&repo=mobile").decode()
        self.assertIn("Engineering overview", home)
        self.assertIn("Synthetic data", home)
        self.assertIn("Ask DevPulse", home)
        self.assertEqual(json.loads(self.request("/api/chat/status")), {"mode":"simulated","ready":True})
        self.request("/api/chat", 404)
        for asset in ["/app.js", "/app.css", "/pulse.svg", "/charts.js", "/live.js", "/live.css",
                      "/insights.js", "/insights.css", "/chat.js", "/chat.css"]:
            self.assertGreater(len(self.request(asset)), 100)
        self.request("/../devpulse/seed.py", 404)
        self.request("/.git/config", 404)

    def test_live_endpoints(self):
        result = json.loads(self.request("/api/git?days=7"))
        self.assertFalse(result["synthetic"])
        self.assertEqual(len(result["series"]), 7)
        self.assertNotIn("review_minutes", result["current"])
        rows = list(csv.DictReader(io.StringIO(self.request("/api/git.csv?days=7").decode())))
        self.assertEqual(sum(int(row["commits"]) for row in rows), result["current"]["commits"])
        self.assertTrue(all(r["synthetic"] == "False" for r in rows))
        self.request("/api/git?repo=other", 400)
        self.request("/api/git?path=other", 400)
        self.request("/api/git?days=0", 400)
        self.assertFalse(json.loads(self.request("/api/version"))["watch"])
        with patch.object(self.server.live, "report", side_effect=GitError("Unavailable")):
            self.request("/api/git", 503)
            self.assertTrue(json.loads(self.request("/api/overview"))["synthetic"])

    def test_ml_routes_keep_sources_separate(self):
        with patch("devpulse.ml.dashboard.report", return_value=(200, {"synthetic": True})) as model:
            self.assertTrue(json.loads(self.request("/api/ml?repo=mobile"))["synthetic"])
            model.assert_called_once_with("mobile")
        self.request("/api/ml?repo=mobile&repo=infra", 400)
        self.request("/api/ml?mode=live", 400)
        self.request("/api/ml/coverage?repo=mobile", 400)
        with patch("devpulse.ml.__main__.git_coverage", return_value={"commits": 5}) as coverage:
            self.assertEqual(json.loads(self.request("/api/ml/coverage")), {"commits": 5})
            self.assertEqual(coverage.call_args.args[1], self.server.live.root)

    def test_csv_matches_filtered_daily_report(self):
        query = "?days=14&repo=web-app"
        data = json.loads(self.request("/api/overview" + query))
        csv_data = self.request("/api/overview.csv" + query).decode()
        rows = list(csv.DictReader(io.StringIO(csv_data)))
        self.assertEqual(len(rows), 14)
        for row, expected in zip(rows, data["series"], strict=True):
            self.assertEqual(row.pop("repo"), "web-app")
            self.assertEqual(row.pop("synthetic"), "True")
            self.assertEqual(row, {k: "" if v is None else str(v) for k, v in expected.items()})
        self.request("/api/overview.csv?repo=unknown", 400)

    def test_port_is_exclusive(self):
        with self.assertRaises(OSError):
            with create_server(self.server.db_path, self.server.server_port):
                self.fail("A second server bound the same port")

    def test_alert_api_validates_requests_and_persists_actions(self):
        example = dict(key="commit/test", day="2026-01-01", kind="large_change",
                       checks=[dict(metric="files", value=18, limit=15)],
                       evidence=[dict(subject="Example")])
        self.server.live.history.record([example])
        report = json.loads(self.request("/api/insights?days=7"))
        alert = next(a for a in report["alerts"] if a["event_key"] == example["key"])
        self.assertFalse(alert["active"])
        endpoint = "/api/alerts"
        self.assertEqual(json.loads(self.request(endpoint + "?id=" + str(alert["id"]))), example)
        headers = {"X-DevPulse": "review", "Content-Type": "application/json"}
        body = json.dumps({"id": alert["id"], "state": "dismissed"})
        self.request(endpoint, 403, "POST", body)
        self.request(endpoint, 403, "POST", body, {**headers, "Origin": "http://other.invalid"})
        self.request(endpoint, 400, "POST", body.replace("dismissed", "delete"), headers)
        self.request(endpoint, 200, "POST", body, headers)
        result = json.loads(self.request("/api/insights"))
        saved = next(a for a in result["alerts"] if a["id"] == alert["id"])
        self.assertEqual(saved["state"], "dismissed")
        self.request("/api/alerts?id=-1", 404)
        self.request("/api/file?days=7&path=../rules.json", 404)
        self.request("/data/alerts.sqlite3", 404)
