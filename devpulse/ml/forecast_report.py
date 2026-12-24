"""Render verified seven-day forecasts as a standalone offline report."""

from html import escape

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#122541;
font:16px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1120px,94%);margin:3rem auto}h1,h2,h3,p{margin:.4em 0}
h1{font-size:clamp(1.8rem,4vw,3.2rem);letter-spacing:-.04em;line-height:1.1}
header{margin-bottom:2rem}header b{color:#086555;letter-spacing:.13em;font-size:.8rem}
section,article{padding:1.3rem;background:white;border:1px solid #dce3ee;border-radius:16px}
section{margin:1.25rem 0}p,small{color:#465771}a{color:#125cbd}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;white-space:nowrap}
th,td{padding:.7rem .55rem;text-align:right;border-bottom:1px solid #e6eaf0}
th:first-child{text-align:left}thead{font-size:.85rem;color:#465771}
.best{color:#056852;background:#e3faf3;font-weight:bold}
.grid{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));margin:1em 0}
article{background:#fafbfd;padding:1rem}svg{width:100%;display:block}text{font:12px system-ui;fill:#465771}
summary{cursor:pointer;font-weight:650;padding:.75em 0;color:#125cbd}
details{border-top:1px solid #e6eaf0}.actual{color:#162e4d}.ridge{color:#007862}
@media print{body{background:white}article{break-inside:avoid}}
"""


def chart(repo, metric, frame, result):
    """Use a separate labeled y-axis for each repository and chronological cutoffs."""
    frame = frame.sort_values("day")
    low = min(frame.actual.min(), frame.ridge.min())
    high = max(frame.actual.max(), frame.ridge.max())
    margin = max(1, (high - low) * .1)
    low, high = max(0, low - margin), high + margin

    def line(values, color, dash):
        points = " ".join(f"{54 + 290*i/(len(frame)-1):.2f},{13+100*(high-v)/(high-low):.2f}"
                          for i, v in enumerate(values))
        return (f'<polyline fill="none" stroke="{color}" stroke-width="2.5" '
                f'stroke-dasharray="{dash}" points="{points}"/>')

    safe = escape(repo)
    return f"""<article><strong>{safe}</strong>
    <svg role="img" aria-label="{safe} {metric}, actual and forecast by cutoff date" viewBox="0 0 353 143">
    <path d="M54 13h290M54 63h290M54 113h290" stroke="#dce3ee"/>
    <text x="0" y="17">{high:,.0f}</text><text x="0" y="117">{low:,.0f}</text>
    {line(frame.actual, '#162e4d', 'none')}{line(frame.ridge, '#007862', '6 3')}
    <text x="54" y="135">{frame.day.iloc[0]}</text>
    <text x="344" y="135" text-anchor="end">{frame.day.iloc[-1]}</text></svg>
    MAE <b>{result['mae']:,.2f}</b> &nbsp; R² <b>{result['r2']:.3f}</b></article>"""


def section(split, report, rows):
    table, charts = [], []
    for metric, results in report["pooled"].items():
        errors = [r["mae"] for r in results.values()]
        cells = "".join(f'<td class="{"best" if v == min(errors) else ""}">{v:,.2f}</td>'
                        for v in errors)
        ridge = results["ridge"]
        table.append(f"""<tr><th>{metric.title()}</th>{cells}
            <td>{ridge['rmse']:,.2f}</td><td>{ridge['r2']:.3f}</td>
            <td>{ridge['wape_pct']:.1f}%</td></tr>""")
        panels = "".join(chart(repo, metric, group, report["by_repo"][repo][metric]["ridge"])
                         for repo, group in rows[rows.metric == metric].groupby("repo"))
        expanded = " open" if metric == "commits" and split == "test" else ""
        charts.append(f'<details{expanded}><summary>{metric.title()} by repository</summary>'
                      f'<div class="grid">{panels}</div></details>')
    negative = sum(values["ridge"]["r2"] < 0 for group in report["by_repo"].values()
                   for values in group.values())
    total = len(report["by_repo"]) * len(report["pooled"])
    return f"""<section><h2>{split.title()} · {report['origins']} forecasts per target</h2>
    <p>Cutoffs from {report['first_cutoff']} to {report['last_cutoff']} UTC.
    Outcomes through {report['last_outcome']}.</p>
    <div class="scroll"><table><thead><tr><th>Target</th><th>Ridge MAE</th><th>Prior week MAE</th>
    <th>30-day MAE</th><th>Ridge RMSE</th><th>Ridge R²</th><th>Ridge WAPE</th></tr></thead>
    <tbody>{''.join(table)}</tbody></table></div>
    <p><small>Green marks the lowest mean absolute error in each row. Counts are commits or lines.</small></p>
    <h3>How well did Ridge track each repository?</h3>
    <p>R² was negative in <b>{negative} of {total}</b> repository and target pairs. In those cases,
    the observed period mean had lower squared error. That mean is only known after the period.</p>
    <p><b class="actual">━ Actual</b> &nbsp; <b class="ridge">┄ Ridge forecast</b>
    &nbsp; Each chart has its own scale. Dates mark forecast cutoffs.</p>
    {''.join(charts)}</section>"""


def render(provenance, report, rows):
    sections = "".join(section(s, report[s], rows[rows.split == s]) for s in ("test", "validation"))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>DevPulse AI | Ridge evaluation</title><style>{STYLE}</style>
    <main><header><b>DEVPULSE AI &nbsp; / &nbsp; SYNTHETIC DATA &nbsp; / &nbsp; 6.3</b>
    <h1>Seven-day activity forecasts</h1>
    <p>One Ridge model · α = {provenance['alpha']} · {provenance['train_rows']} training rows ·
    Training outcomes through {provenance['last_train_outcome']} UTC</p>
    <p>Each day, the model estimates totals for the following week. Compare it with repeating the
    previous week or multiplying the previous 30 days’ daily average by seven.</p></header>
    {sections}
    <section><h2>Reading the results</h2>
    <p>MAE averages absolute errors. RMSE gives large errors more weight. WAPE divides total
    absolute error by total observed volume. Lower values are better for all three.
    R² compares squared error with predicting the observed mean. Higher is better.</p>
    <p>Differences in repository size can raise pooled R² even when forecasts miss changes
    within each repository. Adjacent forecast windows overlap by six days. The results describe
    five simulated repositories and cannot establish live accuracy. Churn is additions plus deletions.</p>
    <a href="predictions.csv">Forecast rows</a> · <a href="metrics.json">All metrics</a> ·
    <a href="model.json">Model parameters</a></section></main></html>""".encode()
