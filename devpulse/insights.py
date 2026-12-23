"""Explainable, deterministic Git observations over UTC calendar dates."""

import json
import math
from collections import defaultdict
from datetime import date, timedelta

from .storage import ROOT

RULES = ROOT / "rules.json"
DAY = timedelta(days=1)
ALERT_DAYS = 90


class RuleError(ValueError):
    pass


def read_rules(path=RULES):
    try:
        rules = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuleError("Cannot read rules.json. Check the file and its JSON syntax.") from exc

    def check(group, keys, scope):
        if not isinstance(group, dict) or set(group) != set(keys):
            raise RuleError(f"{scope} must contain exactly {', '.join(keys)}.")
        for name in keys:
            value = group[name]
            if name == "enabled":
                if type(value) is not bool:
                    raise RuleError(f"{scope}.enabled must be true or false.")
            elif name == "multiplier":
                if type(value) not in (int, float) or not 1 < value <= 1000:
                    raise RuleError("daily_spike.multiplier must be above 1 and at most 1000.")
            elif name not in ("large_change", "daily_spike"):
                if type(value) is not int or not 1 <= value <= 1_000_000_000:
                    raise RuleError(f"{scope}.{name} must be a positive integer up to 1 billion.")

    check(rules, ["large_change", "daily_spike", "inactive_branch_days"], "rules.json")
    check(rules["large_change"], ["enabled", "additions", "deletions", "files"], "large_change")
    spike = rules["daily_spike"]
    check(spike, ["enabled", "baseline_days", "minimum_active_days", "multiplier",
                  "minimum_commits", "minimum_churn"], "daily_spike")
    if not 7 <= spike["baseline_days"] <= 90 or spike["minimum_active_days"] > spike["baseline_days"]:
        raise RuleError("Use 7–90 baseline days and no more active days than baseline days.")
    return rules


def totals(events):
    return {"commits": len(events), "churn": sum(e["additions"] + e["deletions"] for e in events)}


def analyse(events, today, rules, first_seen=None):
    """Evaluate all eligible days independently of the dashboard's selected range."""
    daily = defaultdict(list)
    findings = []
    size, spike = rules["large_change"], rules["daily_spike"]
    first_alert_day = today - (ALERT_DAYS - 1) * DAY
    for event in events:
        day = date.fromisoformat(event["stamp"][:10])
        if day > today:
            continue
        daily[day].append(event)
        if not size["enabled"] or day < first_alert_day:
            continue
        checks = [{"metric": k, "value": event[k], "limit": size[k]}
                  for k in ("additions", "deletions", "files") if event[k] > size[k]]
        if checks:
            findings.append(dict(key="commit/" + event["oid"], kind="large_change",
                                 day=day.isoformat(), checks=checks, evidence=[event]))

    earliest = min(daily, default=today)
    if first_seen:
        earliest = min(first_seen, earliest)
    days = max(0, (today - earliest).days)
    monday = today - today.weekday() * DAY
    weeks = []
    for offset in range(1, 9):
        start = monday - offset * 7 * DAY
        if start < earliest:
            break
        commits = [e for i in range(7) for e in daily.get(start + i * DAY, [])]
        weeks.append(dict(start=start.isoformat(), end=(start + 6 * DAY).isoformat(),
                          **totals(commits), evidence=commits))

    n = spike["baseline_days"]
    coverage = {"complete_days": days, "baseline_days": n, "active_days": 0,
                "required_active_days": spike["minimum_active_days"], "ready": False}
    # Yesterday is the latest candidate. Today is still in progress.
    for back in range(1, ALERT_DAYS):
        candidate = today - back * DAY
        start = candidate - n * DAY
        baseline = [dict(date=(start + i * DAY).isoformat(), **totals(daily.get(start + i * DAY, [])))
                    for i in range(n)]
        active = sum(row["commits"] > 0 for row in baseline)
        ready = start >= earliest and active >= spike["minimum_active_days"]
        if back == 1:
            coverage.update(active_days=active, ready=ready)
        if not spike["enabled"] or not ready or candidate not in daily:
            continue
        observed = totals(daily[candidate])
        checks = []
        for key, value in observed.items():
            total = sum(b[key] for b in baseline)
            minimum = spike["minimum_" + key]
            threshold = total * spike["multiplier"] / n
            if value >= minimum and value > threshold:
                checks.append(dict(metric=key, value=value, minimum=minimum,
                                   total=total, days=n, multiplier=spike["multiplier"],
                                   required=max(minimum, math.floor(threshold) + 1)))
        if checks:
            findings.append(dict(key="day/" + candidate.isoformat(), kind="daily_spike",
                                 day=candidate.isoformat(), checks=checks, baseline=baseline,
                                 evidence=daily[candidate]))
    return {"weeks": weeks, "coverage": coverage, "rules": rules}, findings
