"""Offline report for the single Module 6.3.2 comparison."""

from html import escape

from .comparison_report import LABELS, SECTIONS, change, table
from .forecast_report import STYLE

NAMES = {"forest": "Random Forest", **LABELS}
PANELS = {
    "new_cycles": ("New histories · release cycles", "Five new simulations with seasonal demand, release cycles and pauses."),
    "new_original": ("New histories · original generator", "Five new 210-day simulations of the original workload."),
    **SECTIONS,
}


def comparisons(scores):
    summary, detail = [], []
    for metric, group in scores.groupby("metric", sort=False):
        results = group.set_index("method")
        errors = results.mae
        row = [metric.title()]
        for key in NAMES:
            number = f"{errors[key]:,.2f}"
            row.append(f'<b class="best">{number}</b>' if errors[key] == errors.min() else number)
            m = results.loc[key]
            detail.append([metric.title(), NAMES[key], f"{m.rmse:,.2f}", f"{m.r2:.3f}", f"{m.wape_pct:.2f}%"])
        summary.append([*row, change(errors.ridge_v2, errors.forest)])
    return f"""{table(["MAE", *NAMES.values(), "vs. v2"], summary)}
    <details><summary>RMSE, R² and weighted absolute percentage error</summary>
    {table(["Target", "Method", "RMSE", "R²", "WAPE"], detail)}</details>"""


def panel(key, scores, repos):
    title, note = PANELS[key]
    rows = []
    for (repo, metric), values in repos.groupby(["repo", "metric"]):
        r = values.set_index("method")
        rows.append([escape(repo), metric.title(), f"{r.mae.forest:,.2f}", f"{r.mae.ridge:,.2f}",
                     f"{r.mae.ridge_v2:,.2f}", change(r.mae.ridge_v2, r.mae.forest), f"{r.r2.forest:.3f}"])
    return f"""<section><small>{scores['count'].iloc[0]} FORECASTS PER TARGET</small>
    <h2>{title}</h2><p>{note}</p>{comparisons(scores)}
    <details><summary>Results by repository</summary>
    {table(["Repository", "Target", "Forest MAE", "v1 MAE", "v2 MAE", "vs. v2", "Forest R²"], rows)}
    </details></section>"""


def render(scores, repos, new):
    combined = scores[scores.split == "combined_new"]
    cards = []
    for metric, data in new.groupby("metric", sort=False):
        errors = data[["forest", "ridge_v2"]].sub(data.actual, axis=0).abs()
        by_seed = errors.groupby(data.seed).mean()
        wins = int((by_seed.forest < by_seed.ridge_v2).sum())
        # Each paired marker is one synthetic history, ordered by generator then seed.
        marks = "".join(f'<span class="{"win" if row.forest < row.ridge_v2 else "loss"}" '
                        f'title="Seed {seed} · Forest {row.forest:.2f} · Ridge v2 {row.ridge_v2:.2f}">'
                        f'{"+" if row.forest < row.ridge_v2 else "−"}</span>'
                        for seed, row in by_seed.iterrows())
        cards.append(f'<article><b>{metric.title()}</b><h2>{wins} / {len(by_seed)}</h2>'
                     f'<div class="marks">{marks}</div></article>')
    panels = "".join(panel(k, scores[scores.split == k], repos[repos.split == k]) for k in PANELS)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>DevPulse AI | Random Forest comparison</title>
    <style>{STYLE}
    .good{{color:#006854}}.bad{{color:#ae3d22}}td:first-child{{text-align:left}}.best{{padding:3px 6px}}
    .grid{{grid-template-columns:repeat(auto-fit,minmax(min(100%,238px),1fr))}}
    .marks{{display:flex;gap:2px}}.marks span{{flex:1;text-align:center;color:white;border-radius:3px}}
    .marks span:nth-child(6){{margin-left:6px}}.win{{background:#087467}}.loss{{background:#a54a32}}
    </style><main><header><b>DEVPULSE AI &nbsp; / &nbsp; FORECAST EVALUATION &nbsp; / &nbsp; 6.3.2</b>
    <h1>Random Forest vs. Ridge</h1>
    <p>Seven-day forecasts · Five synthetic repositories · One forest with 256 trees</p></header>
    <section><small>450 FORECASTS PER TARGET</small><h2>Ten new synthetic histories</h2>
    <p>Five histories per generator, each with nine non-overlapping weeks of outcomes from
    October 21 through December 22, 2026. Lower mean absolute error (MAE) wins.
    Errors are commits or lines. The last column shows the percentage change in forest
    error relative to Ridge v2. Negative values mean less error.</p>
    {comparisons(combined)}</section>
    <h2>How often did the forest beat Ridge v2?</h2>
    <p>Each mark represents one history. A plus means lower MAE for the forest. The five release-cycle
    histories are on the left and the original generator is on the right.</p><div class="grid">{''.join(cards)}</div>
    {panels}
    <section><h2>Method and limitations</h2>
    <p>Ridge v2 and the forest used the same 3,340 training rows and 33 inputs. One multi-output
    estimator used training-only target scaling, with no tuning runs. Ridge v1 retained its own
    original training data. The simple estimates repeat the previous week or scale the trailing
    30-day rate to a week.</p>
    <p>RMSE emphasizes larger misses. WAPE divides total absolute error by observed volume.
    Pooled R² can reflect repository size. These simulated results cannot establish live performance.</p>
    <a href="metrics.csv">All scores</a> · <a href="repositories.csv">Repository metrics</a> ·
    <a href="predictions.csv">All predictions</a> · <a href="model.json">Model settings</a>
    </section></main></html>""".encode()
