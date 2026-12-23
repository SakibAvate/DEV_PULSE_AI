import csv
import io
import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from devpulse.server import create_server
from devpulse.storage import ROOT


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory(dir=ROOT)
        cls.addClassCleanup(folder.cleanup)
        cls.server = create_server(Path(folder.name) / "sample.db", port=0)
        cls.addClassCleanup(cls.server.server_close)
        thread = Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, path, status=200, method="GET"):
        host, port = self.server.server_address
        self.assertEqual(host, "127.0.0.1")
        conn = HTTPConnection(host, port, timeout=5)
        try:
            conn.request(method, path)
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
        for asset in ["/app.js", "/app.css", "/pulse.svg", "/charts.js"]:
            self.assertGreater(len(self.request(asset)), 100)
        self.request("/../devpulse/seed.py", 404)
        self.request("/.git/config", 404)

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
