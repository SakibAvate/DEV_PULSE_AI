"""Self-contained report for the seven-day file-change evaluation."""

from html import escape

from .comparison_report import table
from .forecast_report import STYLE

NAMES = {"forest": "Random Forest", "weekly": "Historical weekly rate",
         "previous_week": "Changed last week", "always": "Predict every file changed",
         "frequency": "30-day touches"}
SPLITS = {"test": "Primary test", "additional": "Five additional histories", "validation": "Validation"}


def comparison(result):
    binary, rankings = [], []
    for key, m in result["methods"].items():
        if "f1" in m:
            binary.append([NAMES[key], *[f"{m[k]:.2%}" for k in ("accuracy", "precision", "recall", "f1")]])
        if "roc_auc" in m:
            rankings.append([NAMES[key], f"{m['roc_auc']:.3f}", f"{m['average_precision']:.2%}",
                             f"{m['p_at_5']:.2%}", f"{m['p_at_10']:.2%}"])
    repos = []
    for repo, group in result["repositories"].items():
        m = group["methods"]["forest"]
        repos.append([escape(repo), group["examples"], f"{group['positives']/group['examples']:.1%}",
                      f"{m['precision']:.1%}", f"{m['recall']:.1%}", f"{m['roc_auc']:.3f}",
                      f"{m['p_at_5']:.1%}"])
    return f"""<p>{result['positives']:,} of {result['examples']:,} file forecasts were followed by
    a change. The files form {result['rankings']} separate repository and date rankings.</p>
    <h3>Change decisions</h3>
    {table(["Method", "Accuracy", "Precision", "Recall", "F1"], binary)}
    <h3>Ranking quality</h3>
    {table(["Ranking", "ROC-AUC", "Average precision", "Precision @ 5", "Precision @ 10"], rankings)}
    <details><summary>Forest performance by repository</summary>
    {table(["Repository", "Examples", "Changed", "Precision", "Recall", "ROC-AUC", "P @ 5"], repos)}
    </details>"""


def render(scores, rows):
    test = scores["test"]
    m = test["methods"]["forest"]
    cards = []
    for key, title in (("precision", "Precision"), ("recall", "Recall"), ("f1", "F1 score"),
                       ("p_at_5", "Top-five precision")):
        cards.append(f'<article><small>{title}</small><h2>{m[key]:.2%}</h2>'
                     f'<div class="track"><div style="width:{m[key]:.4%}"></div></div></article>')
    matrix = table(["Actual outcome", "Predicted change", "Predicted no change"], [
        ["Changed", f"{m['tp']:,} detected", f"{m['fn']:,} missed"],
        ["Unchanged", f"{m['fp']:,} false alarms", f"{m['tn']:,} correct"]])
    selected = rows[rows.split == "test"]
    latest = selected[(selected.day == selected.day.max()) & (selected.forest_rank <= 5)]
    lists = []
    for repo, part in latest.groupby("repo"):
        files = [[item.forest_rank, escape(item.path), f"{item.probability:.1%}", item.touches_30d,
                  "Changed" if item.y_changed_7d else "Unchanged"] for item in part.itertuples()]
        lists.append(f'<details><summary>{escape(repo)}</summary>' +
                     table(["Rank", "Synthetic path", "Forest score", "Prior 30-day touches", "Outcome"], files)
                     + "</details>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>DevPulse AI | File-change predictions</title><style>{STYLE}
    td:first-child{{text-align:left}}.grid{{grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr))}}
    article h2{{color:#076456;font-size:2rem}}.track{{background:#dfe5ec;border-radius:8px;overflow:hidden}}
    .track div{{height:8px;background:#087567}}h3{{margin-top:1.2rem}}
    </style><main><header><b>DEVPULSE AI &nbsp; / &nbsp; FILE ACTIVITY &nbsp; / &nbsp; 6.5</b>
    <h1>Which files changed in the next week?</h1>
    <p>Random Forest Classifier · Five synthetic repositories · Seven-day horizon</p></header>
    <div class="grid">{''.join(cards)}</div>
    <section><h2>Primary test</h2>{matrix}{comparison(test)}
    <p>Precision at five is the mean fraction of the five highest-ranked files that changed
    in the next week. Each repository and cutoff receives equal weight. Chronological
    test cutoffs span November 21 to December 15, 2026. Consecutive outcomes share six days.</p></section>
    <section><h2>Explore the final test week</h2>
    <p>Five highest scores per repository on {latest.day.max()} UTC and observed outcomes through
    {latest.label_end.max()}. File names are fictional.</p>{''.join(lists)}</section>
    <section><h2>Five additional histories</h2>
    <p>Three non-overlapping forecast weeks per history, using five new random seeds from
    the same generator. This check uses the saved model without retraining.</p>{comparison(scores['additional'])}</section>
    <section><details><summary>Validation results</summary>{comparison(scores['validation'])}</details>
    <h3>How to read the results</h3>
    <p>The classifier uses 11 activity features for previously observed files. A forest score of
    at least 0.50 predicts a change. The weekly baseline uses the fraction of up to 12 previous
    seven-day windows with a change and the same threshold. The 30-day ranking uses touch counts.
    Ties use a deterministic path hash. ROC-AUC measures ranking across changed and unchanged files.
    Average precision summarizes precision across recall levels.</p>
    <p>Popular synthetic files can be easy to rank. These results cannot establish accuracy for
    new files, unseen teams or live repositories. Scores have not been calibrated on live data.</p>
    <a href="metrics.json">Metrics</a> · <a href="predictions.csv">Scored files</a> ·
    <a href="model.json">Model settings</a></section></main></html>""".encode()
