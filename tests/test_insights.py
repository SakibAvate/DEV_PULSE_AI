import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from devpulse.history import AlertHistory
from devpulse.insights import RuleError, analyse, read_rules
from devpulse.storage import ROOT

TODAY = date(2026, 6, 17)  # Wednesday
RULES = {
    "large_change": {"enabled": True, "additions": 500, "deletions": 300, "files": 15},
    "daily_spike": {"enabled": True, "baseline_days": 28, "minimum_active_days": 4,
                    "multiplier": 2.5, "minimum_commits": 5, "minimum_churn": 500},
    "inactive_branch_days": 30,
}


def event(age, added=1, removed=0, files=1, index=0):
    day = TODAY - timedelta(days=age)
    return dict(stamp=f"{day}T12:00:00Z", oid=f"{age}-{index}", subject="Example",
                author="Team", additions=added, deletions=removed, files=files)


class InsightTests(unittest.TestCase):
    def test_size_boundaries_and_short_history(self):
        summary, findings = analyse([event(0, 500, 300, 15), event(0, 501, 301, 16, 1)], TODAY, RULES)
        self.assertEqual(summary["weeks"], [])
        self.assertFalse(summary["coverage"]["ready"])
        self.assertEqual(len(findings), 1)
        self.assertEqual(len(findings[0]["checks"]), 3)
        self.assertEqual(findings[0]["evidence"][0]["oid"], "0-1")

    def test_week_boundaries_and_empty_weeks(self):
        summary, _ = analyse([event(16), event(10, 3, 2), event(9), event(3), event(2, 42)], TODAY, RULES)
        latest, earlier = summary["weeks"]
        self.assertEqual((latest["start"], latest["end"]), ("2026-06-08", "2026-06-14"))
        self.assertEqual((latest["commits"], latest["churn"]), (2, 2))
        self.assertEqual((earlier["commits"], earlier["churn"]), (2, 6))
        self.assertEqual(sum(len(w["evidence"]) for w in summary["weeks"]), 4)
        empty, _ = analyse([event(40)], TODAY, RULES)
        self.assertEqual(empty["weeks"][0]["commits"], 0)

    def test_baseline_excludes_today_and_candidate(self):
        history = [event(day, 100) for day in range(2, 30)]
        candidate = [event(1, 100, index=i) for i in range(5)]
        summary, findings = analyse(history + candidate + [event(0, 400)], TODAY, RULES)
        self.assertTrue(summary["coverage"]["ready"])
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding["kind"], "daily_spike")
        self.assertEqual([check["total"] for check in finding["checks"]], [28, 2800])
        self.assertEqual(finding["evidence"], candidate)
        self.assertEqual(len(finding["baseline"]), 28)
        self.assertFalse(analyse(history[:-1] + candidate, TODAY, RULES)[1])
        # A gap after the first commit is an observed zero, not a missing day.
        self.assertEqual(analyse(history[1:] + candidate, TODAY, RULES)[1][0]["checks"][0]["total"], 27)
        self.assertFalse(analyse([event(29), event(2)] + candidate, TODAY, RULES)[1])

    def test_multiplier_is_strict_and_rules_can_be_disabled(self):
        history = [event(day, 200) for day in range(2, 30)]
        _, findings = analyse(history + [event(1, 500)], TODAY, RULES)
        self.assertFalse(findings)
        disabled = {k: {**v, "enabled": False} if isinstance(v, dict) else v for k, v in RULES.items()}
        self.assertFalse(analyse(history + [event(1, 999)], TODAY, disabled)[1])

    def test_invalid_rules(self):
        with TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder) / "rules.json"
            for bad in [{"enabled": "true"}, {"multiplier": float("nan")}, {"baseline_days": 91},
                        {"minimum_active_days": 30}, {"extra": 10}, {"minimum_commits": False}]:
                config = {**RULES, "daily_spike": {**RULES["daily_spike"], **bad}}
                path.write_text(json.dumps(config))
                with self.assertRaises(RuleError):
                    read_rules(path)

    def test_repository_isolation_and_restart(self):
        with TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder) / "history.sqlite3"
            history = AlertHistory(ROOT, path)
            other = AlertHistory(Path(folder), path)
            _, findings = analyse([event(0, 501)], TODAY, RULES)
            history.record(findings)
            saved, = history.list(set())
            history.review(saved["id"], "acknowledged")
            restarted = AlertHistory(ROOT, path)
            restarted.record(findings)
            after, = restarted.list({findings[0]["key"]})
            self.assertTrue(after["active"])
            self.assertEqual(after["state"], "acknowledged")
            self.assertEqual(other.list(set()), [])
            with self.assertRaises(LookupError):
                other.review(saved["id"], "dismissed")
            for state in ["dismissed", "open"]:
                restarted.review(saved["id"], state)
                self.assertEqual(history.list(set())[0]["state"], state)
            self.assertEqual(restarted.evidence(saved["id"]), findings[0])
