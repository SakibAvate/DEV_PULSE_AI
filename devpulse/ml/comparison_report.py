"""Standalone comparison for the fixed Module 6.3.1 experiment."""

from html import escape

from .forecast_report import STYLE

SECTIONS = {
    "fresh": ("Release cycles and pauses", "Five simulated histories, including the continuation of the training history. Nine weekly cutoffs per repository."),
    "repeat": ("Original generator · unseen histories", "Five new seeds from the original generator. This follow-up check uses the same nine weekly cutoffs. Both models were already frozen."),
    "original": ("Original Module 6.3 test", "The original 25 daily cutoffs per repository. Neighboring seven-day forecasts overlap by six days. This sample was previously evaluated."),
    "validation": ("Candidate validation", "Nine weekly cutoffs per repository from the new simulation before its test period. These forecasts did not select settings."),
}
LABELS = {"ridge": "Ridge v1", "ridge_v2": "Ridge v2", "monthly_rate": "30-day rate", "prior_week": "Prior week"}


def table(headers, rows):
    titles = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{titles}</tr></thead><tbody>{body}</tbody></table></div>'


def change(old, new):
    delta = (new / old - 1) * 100
    color = "good" if delta < 0 else "bad"
    return f'<b class="{color}">{delta:+.1f}%</b>'


def section(split, scores, repos):
    title, note = SECTIONS[split]
    summary, detail, local = [], [], []
    for metric, group in scores.groupby("metric", sort=False):
        results = group.set_index("method")
        row = results.mae
        summary.append([metric.title(), f"{row.ridge:,.2f}", f"{row.ridge_v2:,.2f}",
                        change(row.ridge, row.ridge_v2), f"{row.monthly_rate:,.2f}",
                        f"{row.prior_week:,.2f}", LABELS[row.idxmin()]])
        for method, item in results.iterrows():
            detail.append([metric.title(), LABELS[method], f"{item.rmse:,.2f}",
                           f"{item.r2:.3f}", f"{item.wape_pct:.1f}%"])
    wins = 0
    for (repo, metric), group in repos.groupby(["repo", "metric"]):
        results = group.set_index("method")
        old, new = results.loc["ridge"], results.loc["ridge_v2"]
        wins += int(new.mae < old.mae)
        local.append([escape(repo), metric.title(), f"{old.mae:,.2f}", f"{new.mae:,.2f}",
                      change(old.mae, new.mae), f"{old.r2:.3f}", f"{new.r2:.3f}"])
    return f"""<section><small>{scores['count'].iloc[0]} FORECASTS PER TARGET</small>
    <h2>{title}</h2><p>{note}</p>
    {table(["MAE", "Ridge v1", "Ridge v2", "Change", "30-day rate", "Prior week", "Lowest error"], summary)}
    <p>Ridge v2 reduced error in <strong>{wins} of {len(local)}</strong> repository and target pairs.</p>
    <details><summary>Repository breakdown</summary>
    {table(["Repository", "Target", "v1 MAE", "v2 MAE", "Change", "v1 R²", "v2 R²"], local)}</details>
    <details><summary>All methods and additional metrics</summary>
    {table(["Target", "Method", "RMSE", "R²", "WAPE"], detail)}</details></section>"""


def render(scores, repos):
    panels = "".join(section(key, scores[scores.split == key], repos[repos.split == key]) for key in SECTIONS)
    # Each generator contributes 225 rolling forecasts per target on identical dates.
    paired = scores[scores.split.isin(["fresh", "repeat"])]
    cards = []
    for metric, group in paired.groupby("metric", sort=False):
        means = group.groupby("method").mae.mean()
        bars = "".join(f'<div>{LABELS[k]} <b style="float:right">{means[k]:,.2f}</b></div>'
                       f'<div class="bar {k}" style="width:{100*means[k]/means.max():.3f}%"></div>'
                       for k in ("ridge", "ridge_v2", "monthly_rate"))
        cards.append(f'<article><h3>{metric.title()} {change(means.ridge, means.ridge_v2)}</h3>{bars}</article>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>DevPulse AI | Comparing Ridge forecasts</title>
    <style>{STYLE}
    .good{{color:#006854}}.bad{{color:#ae3d22}}td:first-child{{text-align:left}}
    .grid{{grid-template-columns:repeat(auto-fit,minmax(min(100%,236px),1fr))}}
    h3 b{{float:right}}article{{font-size:.92rem}}.bar{{height:8px;border-radius:4px;margin:.25rem 0 .7rem}}
    .ridge{{background:#344767}}.ridge_v2{{background:#008673}}.monthly_rate{{background:#9baabd}}
    </style><main><header><b>DEVPULSE AI &nbsp; / &nbsp; FORECAST EVALUATION &nbsp; / &nbsp; 6.3.1</b>
    <h1>Where did Ridge v2 improve?</h1>
    <p>Seven-day forecasts · Five synthetic repositories · One additional fit · Original Ridge preserved</p>
    </header><h2>Two generators, equally weighted</h2>
    <p>450 weekly forecasts per target, with outcomes from October 21 through December 22, 2026.
    The combined average is exploratory. The two simulations may occur at different rates in practice.</p>
    <div class="grid">{''.join(cards)}</div>
    <p>Bars show mean absolute error (MAE) in commits or lines. Each target has its own scale.
    <b class="good">Negative changes</b> mean less error than Ridge v1.
    <b class="bad">Positive changes</b> mean more error.</p>
    {panels}<section><h2>How to interpret the comparison</h2>
    <p>The candidate used 730 days of simulated history, inputs relative to each repository's
    recent activity, and one fixed penalty. The generator, features and penalty changed together.
    The experiment cannot isolate which change caused the difference.</p>
    <p>RMSE gives large errors extra weight. WAPE divides absolute errors by actual volume.
    R² can be high when repositories differ in size. Negative R² means squared error exceeded
    that of the observed period mean. Simulated scores cannot establish live performance.</p>
    <a href="all_metrics.csv">All scores</a> · <a href="all_repos.csv">By repository</a> ·
    <a href="predictions.csv">Prediction rows</a> · <a href="replication.csv">Follow-up rows</a>
    </section></main></html>""".encode()
