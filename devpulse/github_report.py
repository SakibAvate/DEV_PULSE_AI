"""GitHub activity reports over a single immutable sync snapshot."""
from collections import Counter
from datetime import date, timedelta
from statistics import median
import time

from .assistant import Rejected


LABELS = dict(commits="Commits", pulls="Pull requests opened", reviews="Reviews submitted",
              issues="Issues opened", merged="Merged PRs from this cohort", active="Active days")
QUESTIONS = dict(volume="Which activity count changed most?",
                 delivery="How many opened pull requests were merged?",
                 consistency="How many days had activity?")
MINIMUM = dict(history=90, active=60, commits=500)


def readiness(events, today):
    dates = [e["day"] for e in events if e["kind"] == "commits" and e["day"] < today]
    history = (date.fromisoformat(today) - date.fromisoformat(min(dates))).days if dates else 0
    values = dict(history=history, active=len(set(dates)), commits=len(dates))
    return dict(values=values, minimum=MINIMUM, ready=all(values[k] >= v for k, v in MINIMUM.items()))


def summarize(events):
    counts = Counter(e["kind"] for e in events)
    pulls = [e for e in events if e["kind"] == "pulls"]
    waits = [p["wait"] for p in pulls if p["wait"] is not None]
    closed = [e["closed_hours"] for e in events if e.get("closed_hours") is not None]
    return dict({k: counts[k] for k in LABELS if k not in ("merged", "active")},
                active=len({e["day"] for e in events}), merged=sum(p["merged"] for p in pulls),
                commit_days=len({e["day"] for e in events if e["kind"] == "commits"}),
                closed=len(closed), reviewed=len(waits),
                review_minutes=round(median(waits), 1) if waits else None,
                resolution_hours=round(median(closed), 1) if closed else None)


def build_report(records, stamp, days, mine, repo, *, complete=False):
    end = date.fromisoformat(stamp[:10]) - timedelta(days=int(complete))
    start = end - timedelta(days=days-1)
    previous = start - timedelta(days=days)
    daily = Counter()
    current, prior, breakdown = [], [], []
    for key, events in records.items():
        if repo and key != repo:
            continue
        rows = [e for e in events if (not mine or e["mine"]) and previous.isoformat() <= e["day"] <= end.isoformat()]
        recent = [e for e in rows if e["day"] >= start.isoformat()]
        earlier = [e for e in rows if e["day"] < start.isoformat()]
        prior.extend(earlier)
        current.extend(recent)
        daily.update(e["day"] for e in recent)
        breakdown.append(dict(id=key, count=len(recent), metrics=summarize(recent), previous=summarize(earlier),
                              coverage=readiness(events, end.isoformat())))
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    return dict(start=dates[0], end=dates[-1], previous_start=previous.isoformat(),
                previous_end=(start-timedelta(days=1)).isoformat(),
                current=summarize(current), previous=summarize(prior), synced=stamp,
                series=[dict(day=d, count=daily[d]) for d in dates],
                breakdown=sorted(breakdown, key=lambda item: -item["count"]), mine=mine, repo=repo)


def answer(report, question, adapter):
    keys = {"volume": ["commits", "pulls", "reviews", "issues"],
            "delivery": ["merged", "pulls"], "consistency": ["active"]}.get(question, [question])
    labels = report.get("labels", LABELS)
    now, before = report["current"], report["previous"]
    facts = [dict(metric=k, current=now[k], previous=before[k], change=now[k]-before[k]) for k in keys]
    if question == "volume":
        facts.sort(key=lambda f: -abs(f["change"]))
    best = facts[0]
    mode = "Verified calculation"
    # Timing medians stay in Python. Only approved integer counters reach the model.
    counters = set(LABELS) | {"closed", "runs", "deployments", "runs_failed", "deployments_failed"}
    if adapter and set(keys) <= counters and all(type(f[k]) is int for f in facts for k in ("current", "previous")):
        # Only constants, UTC dates and integer counters leave the report layer.
        prompt = QUESTIONS.get(question) or ("Compare " + labels[question])
        request = dict(stage="answer", source="aggregate", question=prompt,
                       topic="activity counts", start=report["start"], end=report["end"],
                       facts=facts, options=[dict(operation="compare_" + f["metric"]) for f in facts])
        try:
            choice = adapter.select(request, time.monotonic()+15)
            chosen = next(f for f in facts if "compare_" + f["metric"] == choice["operation"])
            if (chosen is best or
                    (question == "volume" and abs(chosen["change"]) == abs(best["change"]))):
                best, mode = chosen, "Local Qwen · verified"
        except Rejected:
            pass
    text = (f"{labels[best['metric']]} changed from {best['previous']} to {best['current']} "
            f"({best['change']:+g}).")
    if not best["change"]:
        text = f"{labels[best['metric']]} stayed at {best['current']}."
    if question == "volume" and not best["change"]:
        text = "All four activity counts are unchanged."
    if question == "delivery":
        text = (f"{now['merged']} of {now['pulls']} PRs opened this period have merged, "
                f"compared with {before['merged']} of {before['pulls']} in the prior period.")
    return dict(text=text, mode=mode, facts=facts)
