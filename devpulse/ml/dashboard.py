"""Read-only dashboard of five fitted models. Keep the web server independent of ML packages."""

import hashlib
import json
import logging
import threading
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from ..storage import ROOT, open_readonly

DATA = ROOT / "data" / "ml"
SNAPSHOT = "synthetic-v1-2026-12-22-8421.sqlite3"
MODELS = {
    "ridge": ("Ridge v1", "ridge-v1-2026-12-22-8421"),
    "ridge_v2": ("Ridge v2", "comparison-631/ridge-v2"),
    "forest": ("Random Forest Regressor", "forest-632"),
    "isolation": ("Isolation Forest", "isolation-64"),
    "files": ("Random Forest Classifier", "file-change-65"),
}
LOCK = threading.Lock()


def signature(folder):
    """Invalidate the preview if any source, model or snapshot changes."""
    h = hashlib.sha256()
    files = [folder / SNAPSHOT, folder / MODELS["files"][1] / "metrics.json"]
    for key, (_, directory) in MODELS.items():
        files.append(folder / directory / "model.json")
        if key not in ("ridge", "ridge_v2"):
            files.append(folder / directory / "forest.npz")
    for path in files + sorted(Path(__file__).parent.glob("*.py")):
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def load_models(folder):
    import numpy as np
    from . import comparison, forest

    models, arrays = {}, {}
    for key, (_, directory) in MODELS.items():
        raw = (folder / directory / "model.json").read_bytes()
        model = models[key] = json.loads(raw)
        if model["source"] != "synthetic":
            raise ValueError("Wrong model source")
        if key in ("ridge", "ridge_v2"):
            expected = comparison.BASE_HASH if key == "ridge" else forest.V2_HASH
            if comparison.digest(raw) != expected:
                raise ValueError("Ridge parameters changed")
        else:
            path = folder / directory / "forest.npz"
            if comparison.digest(path.read_bytes()) != model.get("forest_sha256", model.get("model_sha256")):
                raise ValueError("Tree data changed")
            with np.load(path, allow_pickle=False) as archive:
                arrays[key] = dict(archive)
    if comparison.digest((folder / SNAPSHOT).read_bytes()) != models["ridge"]["sha256"]:
        raise ValueError("Different synthetic snapshot")
    return models, arrays


def file_scores(commits, changes, dates, models, arrays):
    import numpy as np
    import pandas as pd
    from . import file_change as fc, forest
    from .features import file_features

    events = changes.merge(commits[["commit_id", "repo", "day", "author"]], on="commit_id")
    events["churn"] = events.additions + events.deletions
    parts = []
    for repo, group in events.groupby("repo"):
        features = file_features(group, dates, inference=True)
        parts.append(features[features.day == dates.day.iloc[-1]].assign(repo=repo))
    frame = fc.enrich(pd.concat(parts, ignore_index=True), commits, changes, inference=True)
    model = models["files"]
    if model["features"] != fc.FEATURES or model["classes"] != [0, 1]:
        raise ValueError("Unexpected classifier schema")
    x = frame[fc.FEATURES].to_numpy(dtype=np.float32)
    frame["probability"] = forest.predict(arrays["files"], x, max_depth=model["parameters"]["max_depth"])[:, 1]
    history = events.groupby(["repo", "path", "day"]).size().unstack(fill_value=0)
    history = history.reindex(columns=dates.day.iloc[-14:], fill_value=0)
    frame["history"] = [history.loc[(r.repo, r.path)].tolist() for r in frame.itertuples()]
    return frame.sort_values("probability", ascending=False)


def compute(folder):
    import numpy as np
    import pandas as pd
    from . import comparison, forecast, forest, isolation
    from .features import calendar
    from .history import engineer

    models, arrays = load_models(folder)
    with closing(open_readonly(folder / SNAPSHOT)) as db:
        daily = pd.read_sql_query("SELECT * FROM daily ORDER BY repo, day", db)
        actual = pd.read_sql_query("SELECT * FROM activity WHERE split='test' ORDER BY day,repo", db)
        cases = pd.read_sql_query("SELECT * FROM anomaly WHERE split='test' ORDER BY day,repo,scenario", db)
        commits = pd.read_sql_query("SELECT * FROM commits", db)
        changes = pd.read_sql_query("SELECT * FROM file_changes", db)

    end = date.fromisoformat(daily.day.max())
    dates = calendar(daily.day.min(), end)
    frame = engineer(daily, inference=True)
    frame = frame[(frame.day.isin(actual.day)) | (frame.day == str(end))].reset_index(drop=True)
    frame = frame.merge(actual[["repo", "day", "label_end", *forecast.LABELS]],
                        how="left", on=["repo", "day"], validate="one_to_one")
    rf = models["forest"]
    estimates = {
        "ridge": forecast.predict(models["ridge"], frame),
        "ridge_v2": comparison.predict(models["ridge_v2"], frame),
        "forest": forest.predict(arrays["forest"], frame[rf["features"]],
                                 max_depth=rf["parameters"]["max_depth"]) * frame[["weekly_scale"]].to_numpy(),
    }
    x = isolation.features(cases, daily)
    if list(x.columns) != models["isolation"]["features"]:
        raise ValueError("Unexpected anomaly features")
    threshold = models["isolation"]["threshold"]
    cases["score"] = isolation.score(arrays["isolation"], x)
    cases["flagged"] = cases.score > threshold
    files = file_scores(commits, changes, dates, models, arrays)
    file_eval = json.loads((folder / MODELS["files"][1] / "metrics.json").read_bytes())["test"]
    catalog = {}
    for key, model in models.items():
        catalog[key] = {
            "name": MODELS[key][0], "features": len(model["features"]),
            "samples": model.get("training_rows", model.get("train_rows", model.get("rows", {}).get("train"))),
            "through": model.get("train_end") or model.get("last_train_outcome") or
                       model.get("last_training_day") or model.get("last_training_outcome"),
        }
    result = {}
    for repo, part in frame.groupby("repo"):
        test = part[part.day != str(end)]
        next_row = part[part.day == str(end)].index.item()
        metrics = {}
        for i, metric in enumerate(forecast.METRICS):
            y = test[forecast.LABELS[i]].to_numpy()
            metrics[metric] = {
                "actual": y.astype(int).tolist(),
                "previous": int(round(frame.loc[next_row, metric + "_mean_7d"] * 7)),
                "models": {key: {"next": float(values[next_row, i]),
                                 "series": values[test.index, i].round(3).tolist(),
                                 **forecast.scores(y, values[test.index, i])}
                           for key, values in estimates.items()},
            }
        subset = cases[cases.repo == repo]
        result[repo] = {
            "metrics": metrics, "dates": test.label_end.tolist(),
            "anomalies": subset[["day", "scenario", "commits", "contributors", "churn",
                                 "commits_mean_30d", "churn_mean_30d", "score", "flagged"]].to_dict("records"),
            "detection": isolation.summarize(subset),
            "files": files[files.repo == repo][["path", "probability", "history", "touches_30d",
                                                "authors_30d", "churn_7d", "days_since_change"]].to_dict("records"),
            "ranking": file_eval["repositories"][repo]["methods"]["forest"],
        }
    return dict(synthetic=True, snapshot=str(end), start=str(end + timedelta(days=1)),
                end=str(end + timedelta(days=7)), threshold=threshold, models=catalog, repositories=result)


def cache_path(folder, key):
    return folder / f"dashboard-{key}.json"


@lru_cache(maxsize=1)
def read_dashboard(folder, key):
    cache = cache_path(folder, key)
    if cache.is_file():
        return json.loads(cache.read_bytes())
    return compute(folder)


def report(repo, folder=DATA):
    try:
        with LOCK:
            data = read_dashboard(folder, signature(folder))
    except Exception:
        logging.exception("ML dashboard assets unavailable")
        return 503, {"error": "ML snapshot or model files unavailable. Check the server terminal and local ML files."}
    if repo not in data["repositories"]:
        return 400, {"error": "Select a synthetic repository."}
    return 200, {**data, "repositories": sorted(data["repositories"]), "repo": repo,
                 **data["repositories"][repo]}


if __name__ == "__main__":
    key = signature(DATA)
    result = compute(DATA)
    path = cache_path(DATA, key)
    contents = json.dumps(result, allow_nan=False, separators=(",", ":")).encode()
    if not path.exists():
        with path.open("xb") as output:
            output.write(contents)
    if path.read_bytes() != contents:
        raise ValueError("Existing preview differs from replay")
    print("Scored", len(result["models"]), "models through", result["snapshot"], "without training.")
    print(path)
