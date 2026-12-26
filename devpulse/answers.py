"""Compile closed answer choices from a verified Module 7.1 evidence packet."""

from dataclasses import dataclass
from math import isclose

from .evidence import require


@dataclass(frozen=True)
class Choice:
    operation: str
    refs: tuple[str, ...]
    direction: str
    text: str

    def plan(self):
        # The model sees the operation and local IDs. Display text stays on the server.
        return {"operation": self.operation, "refs": list(self.refs), "direction": self.direction}


def choices(packet):
    scope = packet["scope"]
    facts = {row["field"]: row for row in packet["facts"]}
    require(len(facts) == len(packet["facts"]) == len({row["id"] for row in facts.values()}))
    topic = scope["topic"]
    result = []

    def value(key):
        return facts[key]["value"]

    def add(operation, fields, text, direction="none"):
        refs = tuple(facts[key]["id"] for key in fields)
        result.append(Choice(operation, refs, direction, text))

    def compare(field, label):
        keys = ["current." + field, "previous." + field, "change." + field]
        current, previous = value(keys[0]), value(keys[1])
        if current is None or previous is None:
            return
        require(len({facts[k]["unit"] for k in keys}) == 1)
        delta = value(keys[2])
        require(isclose(current - previous, delta, abs_tol=1e-9))
        suffix = " minutes" if field == "review_minutes" else ""
        direction = "up" if delta > 0 else "down" if delta < 0 else "flat"
        if delta:
            verb = "increased" if delta > 0 else "decreased"
            sentence = (f"{label} {verb} from {previous:g} to {current:g}{suffix}, "
                        f"a change of {abs(delta):g}{suffix}.")
        else:
            sentence = f"{label} stayed at {current:g}{suffix}."
        add("compare_" + field, keys, sentence, direction)

    if topic == "reviews":
        compare("review_minutes", "Median time to first review")
        fields = ("current.over_threshold", "previous.over_threshold")
        now, prior = map(value, fields)
        if now["reviewed"] and prior["reviewed"]:
            add("review_threshold", fields,
                f"First reviews took over {scope['over_minutes']} minutes for "
                f"{now['count']} of {now['reviewed']} PRs, compared with "
                f"{prior['count']} of {prior['reviewed']} in the preceding period.")
        if "pr" in facts:
            row = value("pr")
            add("review_pr", ["pr"], f"PR #{row['pr']} waited {row['minutes']:g} minutes for its first review.")
        middle = value("current.middle_reviews")
        if middle and value("current.review_minutes") is not None:
            waits = " and ".join(f"PR #{r['pr']} ({r['minutes']:g} minutes)" for r in middle)
            add("middle_reviews", ["current.middle_reviews", "current.review_minutes"],
                f"The median of {value('current.review_minutes'):g} minutes comes from {waits}.")
    elif topic == "activity":
        for field, label in (("commits", "Commit count"), ("additions", "Lines added"),
                             ("deletions", "Lines deleted"), ("merged", "Merged PRs"),
                             ("contributors", "Contributor count")):
            if "current." + field in facts:
                compare(field, label)
    elif topic == "deployments":
        compare("deployments", "Production attempts")
        compare("failed", "Failed production attempts")
        fields = ("current.failure_rate", "previous.failure_rate")
        now, prior = map(value, fields)
        if now is not None and prior is not None:
            add("failure_rate", fields, f"The failure rate was {now:g}% versus {prior:g}% in the prior period.")
    elif topic == "forecast":
        for model, label in (("ridge", "Ridge v1"), ("ridge_v2", "Ridge v2"), ("forest", "Random Forest")):
            prediction, mae = model + ".next", model + ".mae"
            require(facts[prediction]["kind"] == "forecast" and facts[mae]["kind"] == "test")
            unit = {"commits": "commits", "churn": "lines of churn",
                    "additions": "added lines", "deletions": "deleted lines"}[scope["metric"]]
            add(model + "_forecast", [prediction, "previous", mae],
                f"{label} forecasts about {value(prediction):.0f} {unit} for the synthetic week. "
                f"The preceding week recorded {value('previous'):g}. "
                f"Historical mean absolute error was {value(mae):.2f} {unit}.")
    elif topic in ("files", "hotspots"):
        field = "top_files" if topic == "files" else "hotspots"
        rows = value(field)
        if rows:
            # Paths are untrusted display data. Never interpolate them into prose or prompts.
            if topic == "files":
                text = f"The highest predicted file-change probability is {rows[0]['probability']:.1%}."
            else:
                text = f"The highest-ranked file appeared in {rows[0]['commits']} commits."
            add(field, [field], text + " See the cited ranking for file names.")
        if topic == "files":
            add("classifier_metrics", ["accuracy", "p_at_5"],
                f"Test accuracy was {value('accuracy'):.2%}. Precision among the five highest-ranked "
                f"files was {value('p_at_5'):.2%}.")
    elif topic == "anomalies":
        summary = value("flagged")
        add("flagged", ["flagged"], f"Isolation Forest flagged {summary['count']} of "
            f"{summary['cases']} synthetic test cases.")
    elif topic == "coverage":
        fields = ("history", "active", "commits")
        passed = sum(value(k)["met"] for k in fields)
        add("coverage", fields, f"The repository met {passed} of {len(fields)} preliminary coverage checks.")
    elif topic == "alert":
        fields = [k for k in facts if k != "contributing_commits"]
        descriptions = []
        for key in fields:
            row = value(key)
            if "exclusive_limit" in row:
                descriptions.append(f"{key} reached {row['value']} against a limit of {row['exclusive_limit']}")
            else:
                descriptions.append(f"{key} reached {row['value']} against a trigger of {row['required']}")
        if descriptions:
            add("rule_trigger", fields + ["contributing_commits"],
                "The recorded rule fired because " + " and ".join(descriptions) + ".")
    return result


def render(packet, choice):
    """Only server-created choices can become text. Return their original report citations."""
    indexed = {row["id"]: row for row in packet["facts"]}
    return {
        "answer": choice.text + " " + " ".join(f"[{ref}]" for ref in choice.refs),
        "citations": [indexed[ref] for ref in choice.refs],
    }
