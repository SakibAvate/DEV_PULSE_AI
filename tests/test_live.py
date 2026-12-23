import json
import os
import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from devpulse.live import GitError, LiveGit
from devpulse.history import AlertHistory
from devpulse.insights import RuleError
from devpulse.storage import ROOT


class LiveGitTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "team project"
        self.root.mkdir()
        self.run_git("init", "-b", "main")
        self.source = LiveGit(self.root)
        self.file = self.root / "two words.txt"

    def run_git(self, *args, author="Alice", days=0):
        stamp = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
        subprocess.run(["git", "-c", "user.name=" + author, "-c", "user.email=test@localhost",
                        "-c", "core.hooksPath=.disabled-hooks", "-c", "commit.gpgsign=false",
                        "-c", "core.autocrlf=false", *args], cwd=self.root,
                       check=True, env=env, capture_output=True)

    def commit(self, body, **kwargs):
        self.file.write_bytes(body)
        self.run_git("add", "--", self.file.name)
        self.run_git("commit", "-m", "<test> change", **kwargs)

    def test_empty_then_commit_then_edit(self):
        empty = self.source.report(7)
        self.assertEqual(empty["current"]["commits"], 0)
        self.assertEqual(empty["recent"], [])
        self.commit(b"one\ntwo\n")
        before = self.source.report(7)
        self.file.write_bytes(b"uncommitted\n")
        unchanged = self.source.report(7)
        self.assertEqual(unchanged["generation"], before["generation"])
        self.commit(b"one\nthree\n", author="Bob")
        after = self.source.report(7)
        self.assertGreater(after["generation"], before["generation"])
        self.assertEqual(after["current"], dict(commits=2, additions=3, deletions=1, contributors=2))
        self.assertEqual(after["series"][-1]["commits"], 2)
        self.assertEqual(after["hotspots"][0]["path"], self.file.name)
        self.assertEqual(after["hotspots"][0]["commits"], 2)
        self.assertEqual(after["recent"][0]["subject"], "<test> change")

    def test_shared_history_and_branch_removal(self):
        self.commit(b"root\n")
        self.run_git("switch", "-c", "second")
        self.commit(b"root\nnew\n")
        self.run_git("switch", "main")
        both = self.source.report(30)
        self.assertEqual(both["current"]["commits"], 2)
        self.assertEqual({b["name"]: b["commits"] for b in both["branches"]}, {"main": 1, "second": 2})
        self.run_git("branch", "-D", "second")
        self.assertEqual(self.source.report(30)["current"]["commits"], 1)
        self.run_git("switch", "--detach")
        self.assertEqual(self.source.report(30)["branch"], "HEAD (detached)")

    def test_time_window_empty_commit_and_binary(self):
        self.commit(b"old\n", days=8)
        self.run_git("commit", "--allow-empty", "-m", "no changes")
        (self.root / "binary.bin").write_bytes(b"\0\1\2")
        self.run_git("add", "binary.bin")
        self.run_git("commit", "-m", "binary")
        result = self.source.report(7)
        self.assertEqual(result["current"]["commits"], 2)
        self.assertEqual(result["previous"]["commits"], 1)
        self.assertEqual(result["current"]["additions"], 0)
        self.assertEqual(result["hotspots"][0]["path"], "binary.bin")
        self.assertEqual(self.source.report(14)["current"]["commits"], 3)

    def test_non_repository_and_invalid_period(self):
        with self.assertRaises(GitError):
            LiveGit(self.root.parent).report(30)
        with self.assertRaises(ValueError):
            self.source.report(3)

    def test_sync_and_edit_rules_without_restarting(self):
        config = self.root.parent / "rules.json"
        rules = json.loads((ROOT / "rules.json").read_text())
        rules["large_change"].update(enabled=True, additions=2)
        config.write_text(json.dumps(rules))
        store = AlertHistory(self.root, self.root.parent / "alerts.db")
        source = LiveGit(self.root, store, config)
        self.commit(b"a\nb\n", days=45)
        self.run_git("branch", "old")
        self.assertEqual(source.report(7, insights=True)["alerts"], [])
        self.commit(b"a\nb\nc\nd\ne\n")
        result = source.report(7, insights=True)
        self.assertTrue(result["alerts"][0]["active"])
        self.assertEqual(next(r["age"] for r in result["branches"] if r["name"] == "old"), 45)
        self.assertEqual([r["additions"] for r in source.file_history(self.file.name, 7)], [3])
        self.assertEqual(len(source.file_history(self.file.name, 90)), 2)
        rules["large_change"]["enabled"] = False
        config.write_text(json.dumps(rules))
        self.assertFalse(source.report(7, insights=True)["alerts"][0]["active"])
        config.write_text("invalid")
        with self.assertRaises(RuleError):
            source.report(7, insights=True)
        self.assertEqual(source.report(7)["current"]["commits"], 1)

    def test_real_git_weeks_and_spike_survive_restart(self):
        config = self.root.parent / "rules.json"
        config.write_text(json.dumps({
            "large_change": {"enabled": False, "additions": 1, "deletions": 1, "files": 1},
            "daily_spike": {"enabled": True, "baseline_days": 28, "minimum_active_days": 4,
                            "multiplier": 2.5, "minimum_commits": 5, "minimum_churn": 500},
            "inactive_branch_days": 30,
        }))
        db = self.root.parent / "history.sqlite3"
        live = LiveGit(self.root, AlertHistory(self.root, db), config)
        self.commit(b"first\n", days=60)
        self.run_git("branch", "archive")
        for age in (25, 18, 11, 4):
            self.commit(f"week {age}\n".encode(), days=age)
        before = live.report(30, insights=True)
        self.assertFalse(before["alerts"])
        self.assertGreaterEqual(len(before["insights"]["weeks"]), 7)
        archive = next(b for b in before["branches"] if b["name"] == "archive")
        self.assertGreaterEqual(archive["age"], before["insights"]["rules"]["inactive_branch_days"])
        self.assertEqual(archive["commits"], 0)
        self.commit(b"line\n" * 600, days=1)
        after = live.report(30, insights=True)
        alert, = after["alerts"]
        self.assertEqual(alert["kind"], "daily_spike")
        self.assertEqual(alert["checks"][0]["value"], 601)
        self.assertEqual(alert["checks"][0]["total"], 8)
        self.assertEqual(live.history.evidence(alert["id"])["evidence"][0]["oid"], after["recent"][0]["oid"])
        live.history.review(alert["id"], "dismissed")
        restored = LiveGit(self.root, AlertHistory(self.root, db), config)
        saved, = restored.report(30, insights=True)["alerts"]
        self.assertEqual(saved["state"], "dismissed")

    def test_vscode_paths_and_tasks(self):
        settings = ROOT / ".vscode"
        launch = json.loads((settings / "launch.json").read_text())
        tasks = json.loads((settings / "tasks.json").read_text())
        json.loads((settings / "settings.json").read_text())
        self.assertEqual(launch["configurations"][0]["module"], "devpulse.server")
        self.assertEqual({t["type"] for t in tasks["tasks"]}, {"process"})
        self.assertTrue(all(t["command"] == launch["configurations"][0]["python"] for t in tasks["tasks"]))
        self.assertTrue(any("watch" in t["args"] for t in tasks["tasks"]))
        self.assertTrue(any("monitor" in t["args"] for t in tasks["tasks"]))
