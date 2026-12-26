"""Validated report questions with a deterministic simulator as the dashboard default."""

import json
import re
import threading
import time
from concurrent.futures import Future
from typing import Protocol

from . import answers, retrieval
from .evidence import SnapshotChanged
from .seed import REPOSITORIES


class Provider(Protocol):
    def complete(self, request: dict, *, timeout: float) -> str:
        """Return one JSON choice from request['options'] within the remaining budget."""
        ...


class Simulated:
    """Fixed responses for integration checks. No inference or network traffic."""

    ROUTES = {
        "how long until someone looked at my changes": "reviews",
        "did production releases go through": "deployments",
        "which paths were touched most": "hotspots",
        "are we prepared for modeling": "coverage",
        "which paths might change soon": "files",
        "what looks abnormal": "anomalies",
    }

    def complete(self, request, *, timeout):
        words = request["question"].casefold().strip(" ?.")
        options = request["options"]
        if request["stage"] == "route":
            topic = self.ROUTES.get(words)
            return json.dumps({"topic": topic if {"topic": topic} in options else None})
        return json.dumps(options[0])


def focus(question, filters, options):
    """A valid operation for the report can still contradict an explicit question."""
    topic = filters["topic"]
    if topic == "reviews" and "pr" in filters:
        return [o for o in options if o.operation == "review_pr"]
    rules = {
        "reviews": [(r"middle|which .*median", "middle_reviews"),
                    (r"over \d|more than|threshold|over four", "review_threshold"),
                    (r"median|slower|faster", "compare_review_minutes")],
        "deployments": [(r"failure rate|percent", "failure_rate"), (r"fail", "compare_failed")],
        "activity": [(r"addition|added", "compare_additions"), (r"deletion|deleted", "compare_deletions"),
                     (r"contributor", "compare_contributors"), (r"merged", "compare_merged"),
                     (r"commits|check[- ]?ins", "compare_commits")],
        "forecast": [(r"ridge v?2", "ridge_v2_forecast"),
                     (r"\b(?:random forest|tree[- ]ensemble|forest regressor)\b", "forest_forecast"),
                     (r"ridge", "ridge_forecast")],
        "files": [(r"accuracy|precision", "classifier_metrics")],
    }
    for pattern, operation in rules.get(topic, ()):
        if re.search(pattern, question, re.I):
            return [o for o in options if o.operation == operation]
    return options


class Rejected(Exception):
    """No usable selection within the allowed choices."""


def project_facts(packet, selected_ids):
    """Keep scalar measurements and known aggregates, never raw nested records."""
    result = []
    allowed = {"count", "reviewed", "value", "minimum", "met", "required", "exclusive_limit",
               "cases", "threshold", "minutes", "baseline_total", "days", "multiplier"}
    for row in packet["facts"]:
        if row["id"] not in selected_ids:
            continue
        value = row["value"]
        if isinstance(value, dict):
            value = {k: v for k, v in value.items() if k in allowed and type(v) in (int, float, bool)}
            if row["field"].endswith(".over_threshold"):
                value["over_minutes"] = packet["scope"]["over_minutes"]
        elif isinstance(value, list) and value and row["field"] in ("top_files", "hotspots"):
            key = "probability" if row["field"] == "top_files" else "commits"
            value = value[0][key]
        if type(value) in (int, float) or (isinstance(value, dict) and value):
            result.append({k: row[k] for k in ("id", "field", "kind", "unit")} | {"value": value})
    return result


def unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise Rejected
    return data


class Adapter:
    """One in-flight call per provider. A timed-out worker retains its slot until it exits."""

    def __init__(self, provider: Provider | None, timeout=15.0, *, sources=None):
        self.provider = provider
        self.sources = frozenset(retrieval.TOPICS if sources is None else sources)
        self.timeout = timeout
        self.slot = threading.BoundedSemaphore(1)

    def select(self, request, deadline):
        remaining = deadline - time.monotonic()
        if self.provider is None or remaining <= 0 or not self.slot.acquire(blocking=False):
            raise Rejected
        future = Future()

        def worker():
            try:
                # Detach the request so even a faulty provider cannot mutate the allowlist.
                payload = json.loads(json.dumps(request, allow_nan=False))
                reply = self.provider.complete(payload, timeout=remaining)
            except Exception:
                self.slot.release()
                future.set_exception(Rejected())
            else:
                self.slot.release()
                future.set_result(reply)

        threading.Thread(target=worker, daemon=True).start()
        try:
            raw = future.result(timeout=max(0, deadline - time.monotonic()))
            if time.monotonic() > deadline or not isinstance(raw, str) or len(raw) > 1024:
                raise Rejected
            reply = json.loads(raw, object_pairs_hook=unique_object)
        except (TimeoutError, ValueError, RecursionError):
            raise Rejected from None
        # Disallow extra prose, changed directions, arbitrary fields, shuffled IDs and new links.
        if reply not in request["options"]:
            raise Rejected
        return reply

    def status(self):
        if self.provider is None:
            return {"mode": "disabled", "ready": False}
        if isinstance(self.provider, Simulated):
            return {"mode": "simulated", "ready": True}
        return {"mode": "local", "ready": self.provider.ready()}

    def chat(self, server, body):
        """The dashboard chat never accepts Git filters, even in simulation."""
        if not isinstance(body, dict):
            raise ValueError("Provide a question and synthetic report filters.")
        body = body.copy()
        context = body.pop("context", None)
        question, filters = validate(body)
        source = filters["source"]
        if source not in ("sample", "ml"):
            raise ValueError("Chat is limited to synthetic reports.")
        if context is not None:
            if (not isinstance(context, dict) or set(context) != {"topic", "snapshot"} or
                    context["topic"] not in retrieval.TOPICS[source] or
                    not isinstance(context["snapshot"], str) or
                    not re.fullmatch("[a-f0-9]{64}", context["snapshot"])):
                raise ValueError("Invalid follow-up context.")
            matches = retrieval.matching_topics(question, source)
            follow_up = re.search(r"^(and |what about |how about |which ones|how many |why |did (they|it) |"
                                  r"how did (they|it) |what was (it|the median)|compare (them|it))", question, re.I)
            if (filters.get("topic", context["topic"]) == context["topic"] and
                    (matches == [context["topic"]] or (not matches and follow_up))):
                filters.update(context)
        return self.ask(server, {"question": question, "filters": filters})

    def ask(self, server, body):
        question, filters = validate(body)
        source = filters["source"]
        if source not in self.sources:
            raise ValueError("This assistant is restricted to synthetic reports.")
        mode = "simulated" if isinstance(self.provider, Simulated) else (
            "disabled" if self.provider is None else "local")
        deadline = time.monotonic() + self.timeout
        topics = retrieval.TOPICS[source]
        clarify = dict(mode=mode, status="clarify", topics=list(topics),
                       message="Choose one supported report and confirm the selected filters.")
        matches = retrieval.matching_topics(question, source)
        if len(matches) > 1 or any(key not in topics for key in matches):
            return clarify
        topic = filters.get("topic")
        if topic and matches and matches != [topic]:
            return clarify
        safe_question = redact(question, filters.get("repo"), server.live.root.name)
        if not topic and not matches:
            try:
                route = self.select(dict(stage="route", source=source, question=safe_question,
                                         options=[{"topic": t} for t in topics] + [{"topic": None}]), deadline)
            except Rejected:
                return clarify
            topic = route["topic"]
            if topic is None:
                return clarify
        filters["topic"] = topic or matches[0]
        packet = retrieval.retrieve(server, filters)
        options = focus(question, filters, answers.choices(packet))
        choice = None
        if options:
            scope = packet["scope"]
            selected_ids = {ref for option in options for ref in option.refs}
            facts = project_facts(packet, selected_ids)
            request = dict(stage="answer", source=source, question=safe_question,
                           topic=filters["topic"], start=scope["start"], end=scope["end"],
                           facts=facts, options=[option.plan() for option in options])
            try:
                selected = self.select(request, deadline)
                choice = next(option for option in options if option.plan() == selected)
            except Rejected:
                pass

        # The underlying report may have changed during either a successful or failed call.
        if not retrieval.verify(server, filters, packet):
            raise SnapshotChanged("Evidence changed during the request. Refresh the report and retry.")
        result = dict(mode=mode, scope=packet["scope"], snapshot=packet["snapshot"],
                      retrieved_at=packet["retrieved_at"], notes=list(packet["notes"]))
        if re.search(r"\b(why|cause|caused|responsible)\b", question, re.I) and filters["topic"] != "alert":
            result["notes"].append("The available evidence cannot establish the cause.")
        if choice is None:
            return dict(result, status="evidence", facts=packet["facts"],
                        message="No validated answer is available. Showing verified report facts.")
        return dict(result, status="answered", operation=choice.operation, **answers.render(packet, choice))


SECRET = re.compile(r"(?i)(?:\b(?:password|authorization|secret|api[_ -]?key|token)\s*[:=]|"
                    r"\bbearer\s+\S+|-----BEGIN |(?:sk-|gh[pousr]_|github_pat_)\S{8,}|"
                    r"[A-Za-z0-9_+=/-]{40,})")
PRIVATE = re.compile(r"(?:\S*[/\\]\S*|\S+@\S+|\b[0-9a-fA-F]{7,40}\b|"
                     r"\b[\w.-]+\.[a-zA-Z]{1,10}\b)")


def redact(question, repo, root_name):
    result = PRIVATE.sub("[item]", question)
    for name in (repo, root_name, *(r[0] for r in REPOSITORIES)):
        if name and name != "all":
            result = re.sub(re.escape(name), "[repository]", result, flags=re.I)
    return result


def validate(body):
    if not isinstance(body, dict) or set(body) != {"question", "filters"}:
        raise ValueError("Provide a question and filters.")
    question, filters = body["question"], body["filters"]
    if (not isinstance(question, str) or not 1 <= len(question.strip()) <= 256 or
            not question.isprintable() or SECRET.search(question)):
        raise ValueError("Use a short, single-line question without credentials.")
    if not isinstance(filters, dict) or any(type(v) is not str or not v.strip() for v in filters.values()):
        raise ValueError("Provide nonempty string filters.")
    source = filters.get("source")
    if source not in retrieval.TOPICS or set(filters) - {
            "source", "topic", "repo", "snapshot", "days", "pr", "minutes", "metric", "id"}:
        raise ValueError("Invalid source or filter.")
    if "topic" in filters and filters["topic"] not in retrieval.TOPICS[source]:
        raise ValueError("This topic is unavailable for the selected source.")
    repo = filters.get("repo")
    if (source == "live") != (repo is None):
        raise ValueError("Select a sample repository for sample and ML reports only.")
    for name, *_ in REPOSITORIES:
        if name != repo and re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", question, re.I):
            raise ValueError("The question conflicts with the selected repository.")
    for pattern, key, default in ((r"\b(\d+)[ -]days?\b", "days", "7"),
                                  (r"\bpr\s*#?(\d+)\b", "pr", None),
                                  (r"\balert\s*#?(\d+)\b", "id", None)):
        for number in re.findall(pattern, question, re.I):
            if filters.get(key, default) != number:
                raise ValueError("The question conflicts with the selected filters.")
    for number, unit in re.findall(r"\b(\d+)\s*(hours?|minutes?)\b", question, re.I):
        minutes = int(number) * (60 if unit.lower().startswith("hour") else 1)
        if str(minutes) != filters.get("minutes", "240"):
            raise ValueError("Set the requested review threshold using the minutes filter.")
    if source == "ml":
        for metric in ("churn", "additions", "deletions", "commits"):
            if re.search(rf"\b{metric}\b", question, re.I) and metric != filters.get("metric", "commits"):
                raise ValueError("The question conflicts with the selected forecast metric.")
    return question.strip(), filters.copy()
