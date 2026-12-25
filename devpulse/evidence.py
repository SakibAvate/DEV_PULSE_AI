"""Bounded retrieval of local report facts. No prompt, generated query or model calls."""

import hashlib
import json
import math
import re
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from statistics import median
from urllib.parse import urlencode

from . import analytics
from .ml import dashboard
from .storage import metadata, open_readonly


class EvidenceError(Exception):
    """The available records cannot substantiate the requested facts."""


class SnapshotChanged(EvidenceError):
    """A pinned set of citations is no longer current."""


def require(condition):
    if not condition:
        raise EvidenceError("Inconsistent report evidence. Refresh the source and try again.")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def link(report, **filters):
    return "/api/" + report + ("?" + urlencode(filters) if filters else "")


class Evidence:
    """Each numbered fact carries its own report locators and calculation."""

    def __init__(self, source, topic, repo, start, end, **scope):
        self.scope = dict(source=source, topic=topic, repo=repo, start=start, end=end,
                          timezone="UTC", **scope)
        self.facts = []
        self.notes = []

    def add(self, field, value, unit, url, selector, *, kind="observed", calculation=None):
        citation = dict(report=url, selector=selector)
        if calculation:
            citation["calculation"] = calculation
        self.facts.append(dict(id=f"E{len(self.facts) + 1}", field=field, value=value,
                               unit=unit, kind=kind, citation=citation))

    def packet(self, pinned):
        require(self.facts)
        # Polling an unchanged dashboard advances the clock, not the evidence.
        identity = {k: v for k, v in self.scope.items() if k != "synced"}
        snapshot = digest([identity, self.facts])
        if pinned and pinned != snapshot:
            raise SnapshotChanged("Evidence changed. Retrieve a fresh snapshot before comparing.")
        return dict(scope=self.scope, snapshot=snapshot, retrieved_at=datetime.now(UTC).isoformat(),
                    facts=self.facts, notes=self.notes)


def comparison(e, report, key, unit, url):
    current, previous = (report[p][key] for p in ("current", "previous"))
    for period, value in (("current", current), ("previous", previous)):
        field = period + "." + key
        e.add(field, value, unit, url, field)
    if previous is None or current is None:
        e.notes.append(f"Insufficient observations to compare {key}.")
        return
    selector = [f"current.{key}", f"previous.{key}"]
    e.add("change." + key, current - previous, unit, url, selector,
          kind="calculated", calculation="current - previous")
    if previous:
        e.add("percent_change." + key, round(100 * (current - previous) / previous, 2),
              "percent", url, selector, kind="calculated",
              calculation="100 × (current - previous) / previous, rounded to 2 decimals")


def check_series(report):
    start = date.fromisoformat(report["start"])
    dates = [str(start + timedelta(days=i)) for i in range(report["days"])]
    require(dates[-1] == report["end"] and [r["date"] for r in report["series"]] == dates)
    for field in ("commits", "additions", "deletions"):
        require(sum(r[field] for r in report["series"]) == report["current"][field])


def sample(db_path, topic, repo, days, minutes, pr):
    filters = dict(repo=repo, days=days)
    with closing(open_readonly(db_path)) as db:
        db.execute("BEGIN")  # One SQLite read snapshot for both periods and all detail rows.
        overview = analytics.report(db, "overview", days, repo)
        check_series(overview)
        e = Evidence("sample", topic, repo, overview["start"], overview["end"],
                     previous_start=overview["previous_start"], dataset=metadata(db), partial_day=False)
        url = link("overview", **filters)
        if topic == "activity":
            for key, unit in (("commits", "commits"), ("additions", "lines"),
                              ("deletions", "lines"), ("merged", "pull requests")):
                comparison(e, overview, key, unit, url)
            return e

        if topic == "reviews":
            comparison(e, overview, "review_minutes", "minutes", url)
            e.scope["over_minutes"] = minutes
            e.notes.append("First review is measured from PR opening. These records cannot establish cause.")
        else:
            comparison(e, overview, "deployments", "attempts", url)
            comparison(e, overview, "failed", "attempts", url)
        for period in ("current", "previous"):
            previous = period == "previous"
            detail = analytics.report(db, topic, days, repo, previous_period=previous)
            start = overview["previous_start" if previous else "start"]
            end = (str(date.fromisoformat(overview["start"]) - timedelta(days=1))
                   if previous else overview["end"])
            require(detail["start"] == start and detail["end"] == end and detail["repo"] == repo)
            rows = detail["rows"]
            require(all(start <= r["event_at"][:10] <= end and (repo == "all" or r["repo"] == repo)
                        for r in rows))
            report_url = link(topic, **filters, **({"period": "previous"} if previous else {}))
            totals = overview[period]
            if topic == "reviews":
                waits = sorted((r["minutes"], r["pr"]) for r in rows)
                n = len(waits)
                require(n == totals["reviewed"] == len({r["pr"] for r in rows}))
                require((median(x for x, _ in waits) if n else None) == totals["review_minutes"])
                middle = waits[(n - 1) // 2:n // 2 + 1] if n else []
                ids = [i for x, i in waits if x > minutes]
                e.add(period + ".over_threshold", dict(count=len(ids), reviewed=n, prs=ids),
                      "pull requests", report_url, "rows[].minutes", kind="calculated",
                      calculation=f"Count first reviews strictly over {minutes} minutes")
                e.add(period + ".middle_reviews", [dict(pr=i, minutes=x) for x, i in middle],
                      "minutes", report_url, "rows[].pr,minutes", kind="calculated",
                      calculation="Middle row or pair ordered by duration then PR number")
                if pr is not None and not previous:
                    row = next((r for r in rows if r["pr"] == pr), None)
                    if not row:
                        raise LookupError("No first review for this PR in the selected period.")
                    e.add("pr", {k: row[k] for k in ("pr", "repo", "opened_at", "event_at", "minutes")},
                          "minutes", report_url, f"rows[pr={pr}]")
            else:
                failed = [r["id"] for r in rows if r["status"] == "failed"]
                require(len(rows) == totals["deployments"] == len({r["id"] for r in rows}))
                require(len(failed) == totals["failed"] and
                        sum(r["status"] == "success" for r in rows) == totals["successful"])
                e.add(period + ".failed_ids", failed, "deployment IDs", report_url,
                      "rows[status=failed].id")
                rate = round(100 * len(failed) / len(rows), 2) if rows else None
                e.add(period + ".failure_rate", rate, "percent", report_url, "rows[].status",
                      kind="calculated", calculation="100 × failures / attempts, null if no attempts")
    return e


def alert(live, alert_id):
    data = live.history.evidence(alert_id)
    day, events = data["day"], data["evidence"]
    url = link("alerts", id=alert_id)
    kind = data["kind"]
    e = Evidence("live", "alert", live.root.name, day, day, alert_id=alert_id, rule=kind)
    require(events and data["checks"] and all(r["stamp"][:10] == day for r in events))
    ids = [r["oid"] for r in events]
    require(len(set(ids)) == len(ids) and all(re.fullmatch("(?:[0-9a-f]{40}|[0-9a-f]{64})", i) for i in ids))
    e.add("contributing_commits", ids, "commit IDs", url, "evidence[].oid")
    for index, check in enumerate(data["checks"]):
        metric = check["metric"]
        if kind == "large_change":
            require(len(events) == 1 and metric in ("additions", "deletions", "files"))
            value = events[0][metric]
            require(value == check["value"] and value > check["limit"])
            result = dict(value=value, exclusive_limit=check["limit"])
        else:
            require(kind == "daily_spike" and metric in ("commits", "churn"))
            baseline = data["baseline"]
            n, total = len(baseline), sum(r[metric] for r in baseline)
            require(n == check["days"] and n > 0 and total == check["total"])
            require(all(r["date"] == str(date.fromisoformat(day) - timedelta(days=n-i))
                        for i, r in enumerate(baseline)))
            required = max(check["minimum"], math.floor(total * check["multiplier"] / n) + 1)
            value = len(events) if metric == "commits" else sum(r["additions"] + r["deletions"] for r in events)
            require(value == check["value"] and value >= required and required == check["required"])
            result = dict(value=value, required=required, baseline_total=total, days=n,
                          multiplier=check["multiplier"], minimum=check["minimum"])
        e.add(metric, result, metric, url, f"checks[{index}]", kind="rule",
              calculation="Recorded threshold checked against contributing commits and any baseline")
    e.notes.append("Historical rule evidence. A threshold crossing alone does not establish a defect.")
    return e


def git_snapshot(live, topic, days):
    data, tips, synced = live.snapshot(days)
    require(data["synthetic"] is False and data["repo"] == live.root.name and data["days"] == days)
    check_series(data)
    e = Evidence("live", topic, data["repo"], data["start"], data["end"],
                 previous_start=str(date.fromisoformat(data["start"]) - timedelta(days=days)),
                 partial_day=True, revisions=digest(tips), synced=synced)
    e.notes.append("Last Live Git scan only. Today is incomplete in UTC. Refresh Live Git to rescan.")
    url = link("git", days=days)
    if topic == "hotspots":
        rows = data["hotspots"]
        require(all(0 < r["commits"] <= data["current"]["commits"] for r in rows))
        e.add("hotspots", [dict(path=r["path"], commits=r["commits"]) for r in rows[:5]],
              "commits per file", url, "hotspots[0:5]")
        e.notes.append("At most five of the dashboard's ranked files. Paths are display text only.")
    else:
        for key in ("commits", "additions", "deletions", "contributors"):
            comparison(e, data, key, "lines" if key in ("additions", "deletions") else key, url)
    return e


def coverage(saved):
    if not saved or saved["through"] != str(datetime.now(UTC).date() - timedelta(days=1)):
        raise LookupError("Refresh Live Git readiness in the ML dashboard first.")
    end = date.fromisoformat(saved["through"])
    e = Evidence("live", "coverage", saved["repo"], str(end - timedelta(days=179)), str(end),
                 synced=saved["synced"], partial_day=False)
    for field in ("history", "active", "commits"):
        value, minimum = saved[field], saved["minimum"][field]
        require(value >= 0 and minimum > 0)
        e.add(field, dict(value=value, minimum=minimum, met=value >= minimum),
              "commits" if field == "commits" else "days", link("ml/coverage"),
              [field, "minimum." + field], kind="calculated", calculation="value >= minimum")
    e.notes.append("Preliminary coverage only. No live forecasts are available.")
    return e


def ml_report(topic, repo, metric):
    status, data = dashboard.report(repo)
    if status == 400:
        raise ValueError("Select one synthetic repository for ML evidence.")
    if status != 200:
        raise EvidenceError("The synthetic ML report is unavailable.")
    require(data["synthetic"] is True and data["repo"] == repo)
    snapshot = date.fromisoformat(data["snapshot"])
    require(data["start"] == str(snapshot + timedelta(days=1)) and
            data["end"] == str(snapshot + timedelta(days=7)))
    url = link("ml", repo=repo)
    start, end = data["start"], data["end"]
    if topic == "anomalies":
        cases = data["anomalies"]
        require(cases and all(r["flagged"] == (r["score"] > data["threshold"]) for r in cases))
        start, end = min(r["day"] for r in cases), max(r["day"] for r in cases)
        require(end <= data["snapshot"])
    e = Evidence("ml", topic, repo, start, end, synthetic=True, through=str(snapshot))
    e.notes.append("Synthetic ML evidence only. These estimates do not describe the live repository.")
    if topic == "forecast":
        values = data["metrics"][metric]
        dates, actual = data["dates"], values["actual"]
        require(len(dates) == len(actual) and dates and dates == sorted(set(dates))
                and dates[-1] == str(snapshot) and values["previous"] == actual[-1])
        base = "metrics." + metric
        e.scope.update(metric=metric, test_window_ends=dates)
        e.add("previous", values["previous"], metric, url, base + ".previous")
        for key in ("ridge", "ridge_v2", "forest"):
            model = values["models"][key]
            path = base + ".models." + key
            series = model["series"]
            require(len(series) == len(actual) and math.isfinite(model["next"]))
            error = sum(abs(x - y) for x, y in zip(actual, series)) / len(actual)
            # The published series is rounded to three decimals, the MAE is full precision.
            require(math.isclose(error, model["mae"], rel_tol=0, abs_tol=0.000501))
            e.add(key + ".next", model["next"], metric, url, path + ".next", kind="forecast")
            e.add(key + ".mae", model["mae"], metric, url,
                  [path + ".mae", path + ".series", base + ".actual", "dates"],
                  kind="test", calculation="Mean absolute error across overlapping 7-day windows")
        e.notes.append("MAE measures historical error. It is not a prediction interval.")
    elif topic == "files":
        rows = data["files"]
        probs = [r["probability"] for r in rows]
        require(rows and all(0 <= p <= 1 for p in probs) and probs == sorted(probs, reverse=True))
        e.add("top_files", [dict(path=r["path"], probability=r["probability"]) for r in rows[:5]],
              "probability", url, "files[0:5]", kind="forecast")
        ranking = data["ranking"]
        total = sum(ranking[k] for k in ("tp", "tn", "fp", "fn"))
        require(total > 0 and 0 <= ranking["p_at_5"] <= 1 and
                math.isclose((ranking["tp"] + ranking["tn"]) / total, ranking["accuracy"]))
        for name in ("accuracy", "p_at_5"):
            e.add(name, ranking[name], "fraction", url, "ranking." + name, kind="test")
        e.notes.append("Precision among the five highest-ranked files differs from overall accuracy.")
    else:
        flagged = [r for r in cases if r["flagged"]]
        scores = data["detection"]
        require(len(flagged) == scores["tp"] + scores["fp"] and
                len(cases) == len(flagged) + scores["fn"] + scores["tn"])
        e.add("flagged", dict(count=len(flagged), cases=len(cases), threshold=data["threshold"]),
              "test cases", url, ["anomalies", "threshold"], kind="test",
              calculation="Count scores strictly above the saved threshold")
        e.add("examples", [{k: r[k] for k in ("day", "scenario", "score", "commits", "churn")}
                           for r in flagged[:5]], "test cases", url, "anomalies[flagged][0:5]", kind="test")
        e.notes.append("These are synthetic test scenarios. Examples are limited to five.")
    return e
