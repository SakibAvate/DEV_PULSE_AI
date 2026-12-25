"""One synthetic seven-day file-change classifier and reproducible held-out rankings."""

import argparse
import json
from contextlib import closing
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score

from ..storage import open_readonly
from . import forecast as v1
from . import forest
from .comparison import digest, save_or_check
from .datasets import build
from .features import INPUTS
from .file_change_report import render
from .pipeline import DIRECTORY, snapshot

RUN = DIRECTORY / "file-change-65"
EXTRA = range(6501, 6506)
PARAMS = dict(n_estimators=256, max_depth=12, min_samples_leaf=30, max_features="sqrt",
              bootstrap=True, random_state=6500, n_jobs=1)
FEATURES = [*INPUTS["file_activity"], "touch_rate_84d", "active_day_rate_84d", "weekly_hit_rate"]
LABEL = "y_changed_7d"
GROUP = ["seed", "repo", "day"]
THRESHOLD = 0.5


def enrich(frame, commits, changes, *, inference=False):
    """Add trailing rates, counting only completed intervals through each cutoff."""
    events = changes.merge(commits[["commit_id", "repo", "day"]], on="commit_id",
                           validate="many_to_one")
    dates = pd.date_range(commits.day.min(), commits.day.max()).strftime("%Y-%m-%d")
    daily = events.groupby(["day", "repo", "path"]).size().unstack(["repo", "path"], fill_value=0)
    daily = daily.reindex(dates, fill_value=0)
    row = daily.index.get_indexer(frame.day)
    col = daily.columns.get_indexer(pd.MultiIndex.from_frame(frame[["repo", "path"]]))
    if (row < 0).any() or (col < 0).any() or (daily.cumsum().to_numpy()[row, col] < 1).any():
        raise ValueError("File was not observed by forecast date")
    weekly = daily.rolling(7).sum()
    # Independently verify the previous week and the entire future label window.
    np.testing.assert_array_equal(weekly.to_numpy()[row, col], frame.touches_7d)
    if not inference:
        if (row + 7 >= len(daily)).any():
            raise ValueError("Incomplete outcome")
        np.testing.assert_array_equal(weekly.to_numpy()[row + 7, col] > 0, frame[LABEL])
    hits = sum((weekly.shift(7 * i) > 0).astype(int) for i in range(12))
    result = frame.copy()
    result["weekly_hit_rate"] = hits.to_numpy()[row, col] / np.minimum((row + 1) // 7, 12)
    result["touch_rate_84d"] = daily.rolling(84, min_periods=1).mean().to_numpy()[row, col]
    result["active_day_rate_84d"] = (daily > 0).rolling(84, min_periods=1).mean().to_numpy()[row, col]
    return result


def inputs():
    path, info = snapshot(v1.SEED, v1.END)
    with closing(open_readonly(path)) as db:
        frame = pd.read_sql_query("SELECT * FROM file_activity ORDER BY rowid", db)
        commits = pd.read_sql_query("SELECT commit_id,repo,day FROM commits", db)
        changes = pd.read_sql_query("SELECT commit_id,path FROM file_changes", db)
    primary = enrich(frame, commits, changes).assign(seed=v1.SEED)
    if primary.split.value_counts().to_dict() != {"train": 26382, "validation": 5760, "test": 6000}:
        raise ValueError("Unexpected primary partition sizes")
    for split, partition in primary.groupby("split"):
        bounds = info["partitions"][split]
        if partition.day.min() < bounds["first_day"] or partition.label_end.max() > bounds["last_day"]:
            raise ValueError("Outcomes cross a partition boundary")
    train = primary[primary.split == "train"]
    parts = [primary[primary.split != "train"]]
    for seed, offset in zip(EXTRA, (0, 1, 3, 4, 6), strict=True):
        tables = build(seed, v1.END)
        sample = tables["file_activity"]
        first = v1.END - timedelta(days=31 - offset)
        # Three disjoint weeks per history, with varied weekdays across histories.
        days = [(first + timedelta(days=7 * i)).isoformat() for i in range(3)]
        sample = sample[(sample.split == "test") & sample.day.isin(days)]
        if sample.groupby("repo").day.nunique().tolist() != [3] * 5:
            raise ValueError("Missing extra evaluation cutoffs")
        extra = enrich(sample, tables["commits"], tables["file_changes"])
        parts.append(extra.assign(seed=seed, split="additional"))
    held = pd.concat(parts, ignore_index=True)
    for rows in (train, held):
        if rows.duplicated([*GROUP, "path"]).any() or not np.isfinite(rows[FEATURES]).all().all():
            raise ValueError("Duplicate or invalid inputs")
        if not (pd.to_datetime(rows.label_end) - pd.to_datetime(rows.day)).dt.days.eq(7).all():
            raise ValueError("Invalid forecast horizon")
    design = {
        "model": "RandomForestClassifier", "parameters": PARAMS, "source": info["source"],
        "seed": v1.SEED, "additional_seeds": list(EXTRA), "features": FEATURES, "target": LABEL,
        "training_rows": len(train), "last_training_outcome": train.label_end.max(),
        "training_sha256": digest(forest.csv(train)), "evaluation_sha256": digest(forest.csv(held)),
        "threshold": THRESHOLD, "classes": [0, 1], "packages": info["packages"],
    }
    return train, held, design


def fit_once(train, held, design, folder):
    if (set(train.split) != {"train"} or set(train.seed) != {v1.SEED} or
            train.label_end.max() >= held.day.min() or set(train[LABEL]) != {0, 1}):
        raise ValueError("Invalid training partition")
    classifier = RandomForestClassifier(**PARAMS)
    folder.mkdir(exist_ok=False)
    classifier.fit(train[FEATURES].to_numpy(dtype=np.float32), train[LABEL].to_numpy())
    path = folder / "forest.npz"
    forest.save_trees(classifier, path, np.ones(2), class_probabilities=True)
    reference = folder / "reference.npy"
    with reference.open("xb") as stream:
        np.save(stream, classifier.predict_proba(held[FEATURES].to_numpy(dtype=np.float32)),
                allow_pickle=False)
    details = dict(design, model_sha256=digest(path.read_bytes()),
                   reference_sha256=digest(reference.read_bytes()))
    save_or_check(folder / "model.json", v1.encode(details), True)


def replay(held, design, folder):
    model = json.loads((folder / "model.json").read_bytes())
    if any(model.get(k) != v for k, v in design.items()):
        raise ValueError("Model design differs from the verified data")
    path, reference = folder / "forest.npz", folder / "reference.npy"
    if digest(path.read_bytes()) != model["model_sha256"] or digest(reference.read_bytes()) != model["reference_sha256"]:
        raise ValueError("Classifier or reference probabilities changed")
    with np.load(path, allow_pickle=False) as saved:
        arrays = dict(saved)
    x = held[FEATURES].to_numpy(dtype=np.float32)
    values = np.concatenate([forest.predict(arrays, x[i:i+512], max_depth=PARAMS["max_depth"])
                             for i in range(0, len(x), 512)])
    expected = np.load(reference, allow_pickle=False)
    np.testing.assert_allclose(values, expected, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(values.sum(axis=1), 1)
    return expected[:, 1]


def ranking(rows, score):
    # Break ties independently of labels and lexical path order (paths encode simulation weights).
    ordered = rows.sort_values([*GROUP, score, "tie"], ascending=[True] * len(GROUP) + [False, True])
    return (ordered.groupby(GROUP).cumcount() + 1).reindex(rows.index)


def predictions(held, probability):
    rows = held[[*GROUP, "split", "path", "label_end", LABEL, *FEATURES]].copy()
    rows["probability"] = probability
    rows["predicted"] = (probability >= THRESHOLD).astype(int)
    rows["tie"] = rows.path.map(lambda path: digest(path.encode()))
    for name, score in (("forest", "probability"), ("frequency", "touches_30d"),
                        ("weekly", "weekly_hit_rate")):
        rows[name + "_rank"] = ranking(rows, score)
    return rows.drop(columns="tie").sort_values([*GROUP, "forest_rank"])


def binary(actual, predicted):
    tn, fp, fn, tp = map(int, confusion_matrix(actual, predicted, labels=[0, 1]).ravel())
    return dict(tp=tp, fp=fp, fn=fn, tn=tn, accuracy=(tp + tn) / len(actual),
                precision=tp / max(1, tp + fp), recall=tp / max(1, tp + fn),
                f1=2 * tp / max(1, 2 * tp + fp + fn))


def summarize(rows):
    actual = rows[LABEL]
    methods = {
        "forest": binary(actual, rows.predicted),
        "previous_week": binary(actual, rows.touches_7d > 0),
        "weekly": binary(actual, rows.weekly_hit_rate >= THRESHOLD),
        "always": binary(actual, np.ones(len(rows), dtype=int)),
    }
    for method, column in (("forest", "probability"), ("frequency", "touches_30d"),
                           ("weekly", "weekly_hit_rate")):
        metrics = methods.setdefault(method, {})
        metrics["roc_auc"] = float(roc_auc_score(actual, rows[column]))
        metrics["average_precision"] = float(average_precision_score(actual, rows[column]))
        for k in (5, 10):
            top = rows[rows[method + "_rank"] <= k]
            metrics[f"p_at_{k}"] = float(top.groupby(GROUP)[LABEL].mean().mean())
    return dict(examples=len(rows), positives=int(actual.sum()), rankings=rows.groupby(GROUP).ngroups,
                methods=methods)


def run(action):
    if action == "train-once" and RUN.exists():
        raise FileExistsError("Run reserved. Use verify without training.")
    train, held, design = inputs()
    print("Training rows", len(train), "Evaluation rows", held.split.value_counts().to_dict())
    if action == "check":
        return
    if action == "train-once":
        fit_once(train, held, design, RUN)
    rows = predictions(held, replay(held, design, RUN))
    scores = {split: dict(summarize(group), repositories={
        repo: summarize(part) for repo, part in group.groupby("repo")})
        for split, group in rows.groupby("split")}
    create = action in ("train-once", "report")
    save_or_check(RUN / "predictions.csv", forest.csv(rows), create)
    save_or_check(RUN / "metrics.json", v1.encode(scores), create)
    save_or_check(RUN / "report.html", render(scores, rows), create)
    for split, result in scores.items():
        display = pd.DataFrame(result["methods"]).T.round(4)
        print(split, display.to_string(na_rep="-"), sep="\n")
    print("Fitted one classifier." if action == "train-once" else "Verified without training.")
    print(RUN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "train-once", "report", "verify"))
    run(parser.parse_args().action)
