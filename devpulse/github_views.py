"""Verified GitHub view models and strict local intent routing for typed questions."""
from collections import Counter
from datetime import date
import re

from .assistant import SECRET
from .github_report import LABELS, QUESTIONS, answer


METRICS = {**LABELS, "review_minutes": "Median first review (minutes)",
           "resolution_hours": "Median issue resolution (hours)", "closed": "Issues closed",
           "runs": "Workflow runs", "runs_failed": "Failed workflow runs",
           "deployments": "Deployments", "deployments_failed": "Failed deployments"}
ROUTES = {
    "commits": r"\bcommits?\b",
    "pulls": r"\b(?:prs?|pull requests?)\b",
    "reviews": r"\breviews?\b",
    "active": r"\b(?:active days?|days?.*active|days?.*activity|consistency)\b",
    "issues": r"\bissues?\b",
    "runs": r"\b(?:actions?|workflow(?:s| runs?)?|ci)\b",
    "deployments": r"\bdeploy(?:ments?|s|ed)?\b",
}


def enrich(report, records, delivery, history):
    keys = [b["id"] for b in report["breakdown"]]
    report["history"] = history
    report["labels"] = METRICS
    report["delivery"] = {}
    alerts = report["alerts"] = []
    cur, prev = report["current"], report["previous"]
    pulls, reviews = [], []
    for key in keys:
        for event in records[key]:
            if not report["start"] <= event["day"] <= report["end"] or (report["mine"] and not event["mine"]):
                continue
            item = dict(repo=key, day=event["day"], number=event.get("number"))
            if event["kind"] == "pulls":
                pulls.append(dict(item, wait=event["wait"], merged=event["merged"], closed=event.get("closed")))
            elif event["kind"] == "reviews":
                reviews.append(item)
    report["pulls"] = sorted(pulls, key=lambda p: p["day"], reverse=True)
    report["reviews"] = sorted(reviews, key=lambda p: p["day"], reverse=True)
    for kind in ("runs", "deployments"):
        sources = [(key, (delivery or {}).get(str(key), {}).get(kind)) for key in keys]
        missing = sum(rows is None for _, rows in sources)
        stats = report["delivery"][kind] = dict(missing=missing, enabled=delivery is not None)
        # Never present a partial selection as a complete delivery report.
        for target in (cur, prev):
            target[kind] = target[kind + "_failed"] = None
        if missing:
            continue
        recent = []
        old = []
        for key, rows in sources:
            for row in rows:
                if report["start"] <= row["day"] <= report["end"]:
                    recent.append(dict(row, repo=key))
                elif report["previous_start"] <= row["day"] <= report["previous_end"]:
                    old.append(row)
        for target, values in ((cur, recent), (prev, old)):
            target[kind] = len(values)
            target[kind + "_failed"] = sum(x["state"] == "failure" for x in values)
        stats.update(counts=dict(Counter(x["state"] for x in recent)),
                     rows=sorted(recent, key=lambda x: x["day"], reverse=True)[:50])
        if cur[kind+"_failed"]:
            alerts.append(dict(title="Failures recorded", view="deployments",
                               detail=f"{cur[kind+'_failed']} of {len(recent)} {METRICS[kind].lower()} failed. "
                                      "This rule flags any failure across all contributors."))
    if prev["commits"] >= 5 and cur["commits"] <= prev["commits"] * .75:
        alerts.append(dict(title="Commit count fell at least 25%", view="overview",
                           detail=f"{prev['commits']} → {cur['commits']} commits. "
                                  "This rule requires at least five prior commits. Today is incomplete."))
    if cur["review_minutes"] is not None and cur["review_minutes"] > 240:
        alerts.append(dict(title="First review exceeded four hours", view="reviews",
                           detail=f"Median wait was {cur['review_minutes']} minutes across {cur['reviewed']} reviewed PRs."))
    for b in report["breakdown"]:
        c = b["coverage"]
        c["needed"] = {k: max(0, v-c["values"][k]) for k, v in c["minimum"].items()}
        dates = [e["day"] for e in records[b["id"]] if e["kind"] == "commits"]
        b["last_commit"] = max(dates, default=None)
        b["idle"] = ((date.fromisoformat(report["end"])-date.fromisoformat(max(dates))).days
                     if dates else None)


def chat_answer(report, question, adapter):
    text = question.strip().lower()
    if not text or len(question) > 256 or not question.isprintable() or SECRET.search(question):
        raise ValueError("Enter a short question without secrets.")
    scope = dict(synced=report["synced"], start=report["start"], end=report["end"],
                 previous_start=report["previous_start"], previous_end=report["previous_end"])
    def note(message, **extra):
        return dict(scope, mode="Local report", text=message, facts=[], **extra)

    days = len(report["series"])
    if (any(int(n) != days for n in re.findall(r"\b(\d+)\s*days?\b", text))
            or re.search(r"\b(yesterday|today|week|month|year|predict|forecast|tomorrow)\b", text)):
        return note("Select the report window above. I can compare that window with the preceding one.")
    if text in (q.lower() for q in QUESTIONS.values()):
        key = next(k for k, v in QUESTIONS.items() if v.lower() == text)
        return dict(scope, **answer(report, key, adapter))
    if re.search(r"\b(repo|repos|repository|repositories)\b", text) and re.search(r"\b(most|top|busiest)\b", text):
        metric = "commits" if "commit" in text else "events"
        totals = [(b["id"], b["metrics"]["commits"] if metric == "commits" else b["count"])
                  for b in report["breakdown"]]
        peak = max(n for _, n in totals)
        if not peak:
            return note(f"No {metric} recorded for the selection.")
        return note(f"The highest count in this selection was {peak} {metric}.",
                    leaders=[k for k,n in totals if n == peak], ranking=sorted(totals,key=lambda row:-row[1]))
    matches = [k for k, p in ROUTES.items() if re.search(p, text)]
    if len(matches) != 1:
        return note("Ask about one metric such as commits, reviews, PRs, issues, active days, workflows or deployments.")
    metric = matches[0]
    if metric == "pulls" and "merg" in text:
        metric = "merged"
    if metric == "issues":
        if re.search("time|hours|resolution|how long", text):
            metric = "resolution_hours"
        elif "closed" in text:
            metric = "closed"
    if metric == "reviews" and re.search("time|median|wait|first|how long", text):
        metric = "review_minutes"
    delivery = metric in ("runs", "deployments")
    if delivery and "fail" in text:
        metric += "_failed"
    now, before = report["current"][metric], report["previous"][metric]
    if now is None or before is None:
        if delivery:
            return note("Delivery data unavailable. Enable the import and check read permissions for every selected repository.")
        return note("Both periods need completed observations for that comparison.")
    result = answer(report, metric, adapter)
    if "why" in text or "cause" in text:
        result["text"] += " Counts alone cannot establish the cause."
    if delivery:
        result["text"] += " Delivery counts include all contributors."
    return dict(scope, **result)
