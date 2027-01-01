"""Retrieve scoped comparisons, validate a local outline and render cited answers."""
from itertools import permutations
import re
import time

from .assistant import Rejected, SECRET
from .github_views import METRICS, ROUTES, chat_answer

LABELS = {**METRICS, "commit_days": "Days with commits", "reviewed": "PRs with an external review"}
ACTIVITY = ("commits", "pulls", "reviews", "issues")
DELIVERY = ("runs", "runs_failed", "deployments", "deployments_failed")
TIMINGS = ("review_minutes", "resolution_hours")
GROUPS = [
    ("commits", "commit_days", "active", "pulls"),
    ("pulls", "merged", "reviewed", "reviews", "review_minutes"),
    ("issues", "closed", "resolution_hours", "active"),
    ("runs", "runs_failed", "deployments", "deployments_failed"),
]
WEEKLY = re.compile(r"\b(weekly (report|summary|recap|update)|this week|last week|past week|last 7 complete days)\b")
SUMMARY = re.compile(r"\b(summary|summari[sz]e|recap|overview|what changed|how did we do)\b")


def weekly_request(question):
    return bool(WEEKLY.search(question.lower()))


def comparison(report, metric, row=None):
    source = row or report
    current = source["metrics" if row else "current"][metric]
    previous = source["previous"][metric]
    change = None if None in (current, previous) else round(current - previous, 2)
    return dict(metric=metric, label=LABELS[metric], current=current, previous=previous,
                change=change, repo=row["id"] if row else report["repo"])


def plan(report, keys, focus, adapter):
    """Check lead, direction and context before rendering a model selection."""
    facts = []
    for key in keys:
        if key in TIMINGS:
            continue
        fact = comparison(report, key)
        if type(fact["current"]) is int and type(fact["previous"]) is int:
            facts.append({k: fact[k] for k in ("metric", "current", "previous", "change")})
    ordered = sorted(facts, key=lambda fact: -abs(fact["change"]))
    eligible = [fact["metric"] for fact in facts]
    if focus not in eligible:
        focus = None
    lead = focus or ordered[0]["metric"]
    secondary = next((item["metric"] for item in ordered if item["metric"] != lead), None)
    delta = comparison(report, lead)["change"]
    expected = dict(lead=lead, trend="up" if delta > 0 else "down" if delta < 0 else "flat", context=secondary)
    if not adapter or not secondary:
        return expected, "calculated", None
    choices = [dict(lead=a, context=b, trend=t) for a, b in permutations(eligible, 2)
               for t in ("up", "down", "flat")]
    request = dict(stage="brief", focus=focus or "summary", facts=facts, options=choices,
                   start=report["start"], end=report["end"])
    try:
        result = adapter.select(request, time.monotonic()+15)
    except Rejected:
        return expected, "fallback", None
    # Tied changes are equally valid leads or context, even when the model changes their order.
    changes = {f["metric"]: f["change"] for f in facts}
    actual = changes[result["lead"]]
    valid_lead = result["lead"] == lead if focus else abs(actual) == abs(delta)
    valid_trend = result["trend"] == ("up" if actual > 0 else "down" if actual < 0 else "flat")
    valid_context = abs(changes[result["context"]]) == abs(changes[secondary])
    if valid_lead and valid_trend and valid_context:
        return result, "verified", result
    return expected, "fallback", result


def sentence(fact):
    old, new, delta = fact["previous"], fact["current"], fact["change"]
    label = fact["label"]
    if delta is None:
        if fact["metric"] in DELIVERY:
            return f"{label} are unavailable for this selection. Check the delivery import and repository permissions."
        if new is None:
            return f"{label} is unavailable because this period has no completed observations."
        return f"{label} was {new}. The earlier period has no comparable observation."
    if not delta:
        return f"{label} held steady at {new}."
    direction = "rose" if delta > 0 else "fell"
    pct = f" ({abs(delta)/old:.1%})" if old else ""
    return f"{label} {direction} from {old} to {new}{pct}."


def brief(report, question, style, adapter, weekly=False):
    if (style not in ("quick", "detailed") or not question.strip() or len(question) > 256
            or not question.isprintable() or SECRET.search(question)):
        raise ValueError("Enter a short question without credentials.")
    text = question.strip().lower()
    result = {k: report[k] for k in ("synced","start","end","previous_start","previous_end","mine","repo")}
    result.update(style=style, weekly=weekly, sections=[], citations=[], mode="Verified calculation",
                  model_status="calculated")
    sections, citations = result["sections"], result["citations"]
    cache = {}

    def cite(key, row=None):
        identity = (key, row["id"] if row else None)
        if identity not in cache:
            fact = comparison(report, key, row)
            fact["id"] = "E" + str(len(citations)+1)
            fact["all_contributors"] = key in DELIVERY or not report["mine"]
            citations.append(fact)
            cache[identity] = fact
        return cache[identity]

    def add(title, message, *facts, repo=None):
        sections.append(dict(title=title, text=message, refs=[f["id"] for f in facts], repo=repo))

    def clarify(message):
        result.update(mode="Check scope", model_status="abstained")
        add("Question", message)
        return result

    if re.search(r"\b(predict|forecast|tomorrow|salary|password|ignore|invent|fabricate)\b", text):
        return clarify("I can compare recorded activity. Select a metric and a reporting window.")
    if any(int(n) != len(report["series"]) for n in re.findall(r"\b(\d+)\s*days?\b", text)):
        return clarify("Choose the matching date range above before comparing periods.")
    if re.search(r"\b(today|yesterday|year|month)\b",text):
        return clarify("Choose the date range above. Comparisons use two equal reporting windows.")
    if re.search(r"\b(which|what) (days|dates)\b", text):
        return clarify("Open Daily event counts in Overview for individual dates. Ask for active days to compare totals.")

    # Resolve the user's intent locally. The model only receives approved numeric comparisons.
    scoped = WEEKLY.sub("", text) if weekly else text
    matches = [key for key, pattern in ROUTES.items() if re.search(pattern, scoped)]
    if re.search(r"\b(files?|authors?|branches?|code|bugs?|lines?|contributors?)\b", scoped):
        return clarify("Choose the contributor filter above and ask about recorded activity counts.")
    broad = weekly and not matches and (not scoped.strip(" .?!") or SUMMARY.search(text)
                                        or "weekly report" in text or "weekly update" in text)
    if not broad:
        base = chat_answer(report, scoped or "summary", adapter if style == "quick" else None)
        if re.search(r"\b(repo|repos|repository|repositories)\b", scoped) and re.search(r"\b(most|top|busiest)\b", scoped):
            if len(matches) > 1 or any(k in ("runs", "deployments") for k in matches):
                return clarify("Rank repositories by one activity count, such as commits or reviews.")
            key = matches[0] if matches else None
            if key == "pulls" and "merg" in scoped:
                key = "merged"
            if key == "issues" and "closed" in scoped:
                key = "closed"
            def count(row):
                return row["metrics"][key] if key else row["count"]
            ranked = sorted(report["breakdown"], key=count, reverse=True)
            label = LABELS[key].lower() if key else "events"
            if not count(ranked[0]):
                return clarify(f"No {label} recorded for the selection.")
            for item in ranked[:5]:
                if style == "quick" and count(item) < count(ranked[0]):
                    break
                refs = [cite(k, item) for k in ((key,) if key else ACTIVITY)]
                add("Repository activity", f"{count(item)} {label} in the selected period.", *refs, repo=item["id"])
            return result
        if not base["facts"]:
            if SUMMARY.search(scoped) and not matches:
                broad = True
            else:
                return clarify(base["text"])
    if broad:
        focus = None
        keys = list(ACTIVITY)
    else:
        focus = base["facts"][0]["metric"]
        keys = list(next((group for group in GROUPS if focus in group), ACTIVITY))
        if style == "quick" or len(base["facts"]) > 1:
            add("Answer", base["text"], *(cite(f["metric"]) for f in base["facts"]))
            result["mode"] = base["mode"]
            if style == "quick":
                if base["mode"].startswith("Local Qwen"):
                    result["model_status"] = "verified"
                return result
    outline, status, _ = plan(report, keys, focus, adapter)
    result.update(model_status=status, mode={"verified":"Local Qwen · verified", "fallback":"Verified fallback",
                                           "calculated":"Verified calculation"}[status])
    lead = focus or outline["lead"]
    context = outline["context"] if lead == outline["lead"] else outline["lead"]
    if not sections:
        fact = cite(lead)
        add("Main finding", sentence(fact), fact)
    if style == "quick":
        return result

    if broad:
        keys = [*ACTIVITY, "active", "merged", "review_minutes", "closed", *DELIVERY]
    if lead in DELIVERY or broad:
        result["delivery_note"] = "Workflow and deployment totals cover all contributors."
    for title, group in (("Related change", [context]), ("Activity", ["commits","commit_days","active"]),
                         ("Pull requests and reviews", ["pulls","merged","reviewed","reviews","review_minutes"]),
                         ("Issues", ["issues","closed","resolution_hours"]),
                         ("Actions and deployments", DELIVERY)):
        refs = [cite(k) for k in group if k in keys and (k,None) not in cache]
        if refs:
            add(title, " ".join(sentence(f) for f in refs), *refs)

    if lead == "commits" or broad:
        counts, days = cite("commits"), cite("commit_days")
        if days["current"] and days["previous"]:
            before = counts["previous"]/days["previous"]
            now = counts["current"]/days["current"]
            if days["change"] == 0:
                detail = "The number of days with commits stayed the same."
            elif (now - before) * days["change"] < 0:
                detail = ("There were more days with commits, but fewer commits per such day."
                          if days["change"] > 0 else
                          "There were fewer days with commits, but more commits per such day.")
            else:
                detail = f"Days with commits changed from {days['previous']} to {days['current']}."
            add("Commits per active commit day",
                f"{detail} Excluding days without commits, the daily average went from {before:.2f} to {now:.2f}.",
                counts, days)
    if len(report["breakdown"]) > 1 and lead in (*ACTIVITY,"merged","closed","active"):
        rows = [(row,comparison(report,lead,row)) for row in report["breakdown"]]
        rows.sort(key=lambda pair:-abs(pair[1]["change"]))
        for row, diff in rows[:2]:
            if diff["change"]:
                ref = cite(lead, row)
                add("Repository change", sentence(ref), ref, repo=row["id"])
    if re.search(r"\b(why|cause|caused|reason)\b", text):
        add("Limits", "These totals show where the change occurred. They cannot establish the cause or measure the effort behind each change.")
    return result
