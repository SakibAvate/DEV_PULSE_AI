"""Standalone summary of held-out Isolation Forest scores."""

from html import escape

from .comparison_report import table
from .forecast_report import STYLE

NAMES = {"test": "Primary test", "milder": "Milder changes",
         "additional": "Five new histories", "validation": "Validation"}
SCENARIOS = {"burst": "Commit burst", "large_diff": "Large diff", "quiet": "Low activity"}


def render(held, metrics, threshold):
    primary = held[held.split == "test"]
    m = metrics["test"]
    cards = "".join(f'<article><small>{label}</small><h2>{m[k]:.2%}</h2><p>{hint}</p></article>'
                    for k, label, hint in [
                        ("precision", "Precision", "Alerts on injected cases"),
                        ("recall", "Recall", "Injected cases detected"),
                        ("f1", "F1 score", "Balances precision and recall"),
                        ("false_positive_rate", "False alarm rate", "Unmodified days flagged")])
    results, breakdown = [], []
    for split, name in NAMES.items():
        group = metrics[split]
        results.append([name, f"{group['tp']}/{group['tp']+group['fn']}",
                        f"{group['fp']}/{group['fp']+group['tn']}",
                        *[f"{group[k]:.2%}" for k in ("precision", "recall", "f1", "false_positive_rate")]])
        for repo, r in group["repositories"].items():
            breakdown.append([name, escape(repo), r["tp"], r["fn"], r["fp"], r["tn"],
                              f"{r['recall']:.1%}", f"{r['false_positive_rate']:.1%}"])
    bars = []
    for key, label in SCENARIOS.items():
        lines = []
        for split in ("test", "milder"):
            case = metrics[split]["scenarios"][key]
            rate = case["detected"] / case["total"]
            lines.append(f"""<p>{NAMES[split]} <b>{case['detected']} / {case['total']}</b></p>
              <div class="track"><div class="{split}" style="width:{rate:.3%}"></div></div>""")
        bars.append(f'<article><strong>{label}</strong>{"".join(lines)}</article>')
    errors = primary[primary.flagged != primary.y_injected.astype(bool)]
    details = [["Missed " + row.scenario if row.y_injected else "False alarm", row.day,
                escape(row.repo), row.commits, f"{row.commits_mean_30d:.1f}", row.churn, f"{row.score:.4f}"]
               for row in errors.sort_values("score").itertuples()]
    controls = primary[primary.scenario == "original"]
    calendar = []
    for label, days in controls.groupby(controls.weekday >= 5):
        calendar.append(["Weekend" if label else "Weekday", len(days), int(days.flagged.sum()),
                         f"{days.flagged.mean():.2%}"])
    matrix = table(["Actual", "Flagged", "No alert"], [
        ["Injected", f"{m['tp']} detected", f"{m['fn']} missed"],
        ["Unmodified", f"{m['fp']} false alarms", f"{m['tn']} correct"]])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>DevPulse AI | Isolation Forest</title><style>{STYLE}
    .four{{grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr))}}
    td:first-child{{text-align:left}}article h2{{font-size:2rem;color:#075b53;margin:0}}
    article p{{font-size:.92rem}}article p b{{float:right}}.track{{background:#e2e9f2;border-radius:8px;overflow:hidden}}
    .track div{{height:10px}}.test{{background:#087567}}.milder{{background:#b15822}}
    </style><main><header><b>DEVPULSE AI &nbsp; / &nbsp; ANOMALY DETECTION &nbsp; / &nbsp; 6.4</b>
    <h1>Which activity changes triggered alerts?</h1>
    <p>One Isolation Forest · Five synthetic repositories · November 21 to December 22, 2026 UTC</p></header>
    <div class="grid four">{cards}</div>
    <section><h2>Primary test · 260 examples</h2>{matrix}
    <p>Each injected case is a modified copy of one repository day. The 160 original days remain
    in the evaluation as controls. An alert on an original day counts as a false alarm, even when
    that day was unusual. Precision depends on the frequency of anomalies, which is high in this test.</p>
    <h3>Detection by severity</h3><div class="grid">{''.join(bars)}</div>
    <p>Primary changes quadruple commits and line counts, add 2,000 lines and remove 800 extra,
    or reduce activity to zero. Milder variants double activity, add 500 and remove 200 extra,
    or roughly halve counts. The two tests use the same dates and controls.</p></section>
    <section><h2>Evaluation sets</h2>
    {table(["Set", "Detected", "False alarms", "Precision", "Recall", "F1", "False alarm rate"], results)}
    <p>The five additional synthetic histories use the primary changes and the same date range.
    Validation controls set the alert threshold. Each row is reported separately.</p>
    <details><summary>Results by repository</summary>
    {table(["Set", "Repository", "Detected", "Missed", "False alarms", "Correct negatives", "Recall", "False alarm rate"], breakdown)}
    </details></section>
    <section><h2>Where the primary test went wrong</h2>
    {table(["Day type", "Unmodified days", "False alarms", "False alarm rate"], calendar)}
    <details open><summary>Review all missed cases and false alarms</summary>
    {table(["Outcome", "Date", "Repository", "Commits", "Prior 30-day mean", "Churn", "Score"], details)}
    </details></section>
    <section><h2>Scoring and calibration</h2>
    <p>The forest learned from 585 unmodified repository days. Its 17 inputs measure activity
    relative to earlier weeks and weekdays, commits per contributor and churn per commit.
    A higher score means the example was easier to isolate. Scores are not probabilities.</p>
    <p>Scores strictly above {threshold:.6f} trigger alerts (threshold rounded here). The cutoff
    allows at most 5% of validation controls to trigger alerts. Future false alarm rates can differ.
    Nothing in this report enables live alerts or measures real incidents.</p>
    <a href="metrics.json">Detailed metrics</a> · <a href="predictions.csv">Scored examples</a> ·
    <a href="model.json">Model settings</a></section></main></html>""".encode()
