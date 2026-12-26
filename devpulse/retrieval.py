"""Route explicit filters or local search terms to allowlisted evidence readers."""

import re
import sqlite3

from . import evidence
from .analytics import WINDOWS


TOPICS = {
    "sample": ("activity", "reviews", "deployments"),
    "live": ("activity", "hotspots", "alert", "coverage"),
    "ml": ("forecast", "files", "anomalies"),
}
KEYWORDS = {
    "activity": ("commits", "check ins", "checkins", "commit activity", "git activity", "line changes", "additions",
                 "deletions", "lines added", "lines deleted", "contributors"),
    "reviews": ("review", "first review", "review time", "wait for feedback", "pull requests", "pr", "prs"),
    "deployments": ("deployment", "delivery", "failure rate", "production attempts"),
    "hotspots": ("changed most", "file changes", "frequent files", "hot files"),
    "alert": ("alerts", "rule", "threshold"),
    "coverage": ("readiness", "ready", "history coverage"),
    "forecast": ("forecasts", "regression", "ridge", "mae", "commit prediction", "next week",
                 "predicted", "regressor"),
    "files": ("classifier", "file ranking", "likely to change", "file probability"),
    "anomalies": ("anomaly", "isolation forest", "unusual"),
}


def matching_topics(terms, source):
    """Search the topic catalog, never repository contents or arbitrary paths."""
    if len(terms) > 256:
        raise ValueError("Use short search terms.")
    text = " " + " ".join(re.findall(r"[a-z0-9]+", terms.lower())) + " "
    if any(f" {name} " in text for name in TOPICS if name != source):
        raise ValueError("Conflicting source. Select one source explicitly.")
    matches = [key for key, aliases in KEYWORDS.items()
               if any(" " + word + " " in text for word in (key, *aliases))]
    if source == "live" and set(matches) == {"hotspots", "files"}:
        # "Hot files" names a live ranking. Explicit probability requests belong to ML.
        if not any(" " + word + " " in text for word in KEYWORDS["files"]):
            return ["hotspots"]
    if source == "ml" and set(matches) == {"forecast", "activity"} and " contributors " not in text:
        return ["forecast"]
    return matches


def match_topic(terms, source):
    matches = matching_topics(terms, source)
    if len(matches) != 1:
        raise ValueError("Choose one report topic. Search terms were ambiguous or unsupported.")
    return matches[0]


def integer(filters, key, default=None, minimum=1):
    raw = filters.pop(key, None)
    if raw is None and default is not None:
        return default
    if raw is None or not re.fullmatch("[0-9]{1,10}", raw) or int(raw) < minimum:
        raise ValueError(f"Invalid or missing {key}.")
    return int(raw)


def retrieve(server, query):
    """All scope comes from validated fields. Search terms only select a topic."""
    if not isinstance(query, dict) or any(not isinstance(v, str) or not v.strip() for v in query.values()):
        raise ValueError("Provide nonempty string filters.")
    filters = query.copy()
    source = filters.pop("source", None)
    if source not in TOPICS:
        raise ValueError("Choose sample, live or ml explicitly.")
    topic = match_topic(filters.pop("terms"), source) if "terms" in filters else filters.pop("topic", None)
    if topic not in TOPICS[source]:
        raise ValueError("Choose an available topic for this source. Options include " +
                         ", ".join(TOPICS[source]) + ".")
    pinned = filters.pop("snapshot", None)
    if pinned and not re.fullmatch("[a-f0-9]{64}", pinned):
        raise ValueError("Invalid evidence snapshot.")
    if source != "live":
        repo = filters.pop("repo", None)
        if not repo or not re.fullmatch("[a-zA-Z0-9_.-]{1,80}", repo) or (source == "ml" and repo == "all"):
            raise ValueError("Choose a repository explicitly.")
    if source == "sample" or topic in ("activity", "hotspots"):
        days = integer(filters, "days", 7)
        if days not in WINDOWS:
            raise ValueError("Choose a 7, 14, 30 or 90 day period.")
    minutes, pr, metric = 240, None, None
    if topic == "reviews":
        minutes = integer(filters, "minutes", 240, minimum=0)
        if "pr" in filters:
            pr = integer(filters, "pr")
    elif topic == "forecast":
        metric = filters.pop("metric", "commits")
        if metric not in ("commits", "additions", "deletions", "churn"):
            raise ValueError("Unknown forecast metric.")
    elif topic == "alert":
        alert_id = integer(filters, "id")
    if filters:
        raise ValueError("Unsupported or conflicting filters for this topic.")
    try:
        if source == "sample":
            result = evidence.sample(server.db_path, topic, repo, days, minutes, pr)
        elif source == "ml":
            result = evidence.ml_report(topic, repo, metric)
        elif topic == "alert":
            result = evidence.alert(server.live, alert_id)
        elif topic == "coverage":
            result = evidence.coverage(server.last_coverage)
        else:
            result = evidence.git_snapshot(server.live, topic, days)
        return result.packet(pinned)
    except (KeyError, IndexError, TypeError, ArithmeticError, sqlite3.Error, OSError) as exc:
        raise evidence.EvidenceError("Report evidence is incomplete or unavailable.") from exc


def verify(server, query, packet):
    """Re-read authoritative facts before accepting cached values or citations."""
    if not isinstance(packet, dict):
        return False
    fresh = retrieve(server, query)
    if not isinstance(packet.get("scope"), dict):
        return False

    def content(data):
        scope = {k: v for k, v in data["scope"].items() if k != "synced"}
        return evidence.digest([scope, data.get("snapshot"), data.get("facts"), data.get("notes")])

    try:
        return content(packet) == content(fresh)
    except (TypeError, ValueError):
        return False
