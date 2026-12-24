"""Module 6.3.1: one approved Ridge fit, repeatable comparisons and read-only replay."""

import argparse
import hashlib
import json
from contextlib import closing

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from ..storage import open_readonly
from . import forecast as v1
from .comparison_report import render
from .datasets import synthetic_commits
from .features import calendar, daily_counts
from .history import FIRST, SEEDS, TRAIN_END, VALID_END, engineer, partition, simulate

BASE_HASH = "f3f2cc4580839e5412cb6996d1734aad0d81d462ede01ece6af87bb50875618b"
ROOT = v1.DIRECTORY / "comparison-631"
RUN = ROOT / "ridge-v2"
ALPHA = 100.0
METHODS = ("ridge", "ridge_v2", "prior_week", "monthly_rate")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def frozen_baseline():
    raw = (v1.OUTPUT / "model.json").read_bytes()
    if digest(raw) != BASE_HASH:
        raise ValueError("Original Ridge model has changed")
    model = json.loads(raw)
    path = v1.DIRECTORY / model["snapshot"]
    if digest(path.read_bytes()) != model["sha256"]:
        raise ValueError("Original synthetic snapshot has changed")
    with closing(open_readonly(path)) as db:
        daily = pd.read_sql_query("SELECT * FROM daily ORDER BY repo, day", db)
        test = pd.read_sql_query("SELECT * FROM activity WHERE split='test' ORDER BY day, repo", db)
    derived = engineer(daily)
    paired = derived.merge(test[["day", "repo"]], on=["day", "repo"], validate="one_to_one")
    pd.testing.assert_frame_equal(paired[test.columns.drop("split")], test.drop(columns="split"),
                                  check_dtype=False, check_exact=True)
    return model, paired.assign(seed=v1.SEED, split="original")


def prepare():
    old, original = frozen_baseline()
    daily = pd.concat([simulate(seed).assign(seed=seed) for seed in SEEDS], ignore_index=True)
    frames = [partition(engineer(group), seed) for seed, group in daily.groupby("seed")]
    data = pd.concat([*frames, original], ignore_index=True)
    features = [name for name in data if name.startswith("x_")]
    if not np.isfinite(data[features + v1.LABELS + ["weekly_scale"]].to_numpy()).all():
        raise ValueError("Non-finite input or target")
    if data.duplicated(["seed", "repo", "day"]).any():
        raise ValueError("Duplicate prediction origin")
    expected = {"train": 3340, "validation": 45, "fresh": 225, "original": 125}
    if data.split.value_counts().to_dict() != expected:
        raise ValueError("Incomplete experiment partitions")
    raw = daily.to_csv(index=False, lineterminator="\n").encode()
    meta = {
        "source": "synthetic", "seeds": list(SEEDS), "training_seed": SEEDS[0],
        "first_day": str(FIRST), "train_end": str(TRAIN_END), "validation_end": str(VALID_END),
        "test_end": str(v1.END), "rows": expected, "daily_sha256": digest(raw),
        "baseline_sha256": BASE_HASH, "features": features, "targets": v1.LABELS,
        "alpha": ALPHA, "solver": "svd", "scale": "max(1, total commits in preceding 56 days / 8)",
        "packages": old["packages"],
    }
    return old, data, meta, raw


def predict(model, data):
    x = data[model["features"]].to_numpy(dtype=float)
    z = (x - model["mean"]) / model["std"]
    relative = z @ np.asarray(model["weights"]).T + model["intercept"]
    return relative * data[["weekly_scale"]].to_numpy()


def fit_once(data, meta, folder):
    train = data[data.split == "train"]
    if (set(train.seed) != {SEEDS[0]} or train.label_end.max() > str(TRAIN_END)
            or len(train) != meta["rows"]["train"]):
        raise ValueError("Unexpected training history")
    x = train[meta["features"]].to_numpy(dtype=float)
    y = train[v1.LABELS].to_numpy(dtype=float) / train[["weekly_scale"]].to_numpy()
    mean, std = x.mean(axis=0), x.std(axis=0)
    std[std < 1e-10] = 1.
    estimator = Ridge(alpha=ALPHA, solver="svd")
    folder.mkdir(exist_ok=False)
    estimator.fit((x - mean) / std, y)
    saved = dict(meta, mean=mean.tolist(), std=std.tolist(),
                 weights=estimator.coef_.tolist(), intercept=estimator.intercept_.tolist())
    with (folder / "model.json").open("xb") as stream:
        stream.write(v1.encode(saved))
    restored = json.loads((folder / "model.json").read_bytes())
    full = data[meta["features"]].to_numpy(dtype=float)
    expected = estimator.predict((full - mean) / std) * data[["weekly_scale"]].to_numpy()
    np.testing.assert_allclose(predict(restored, data), expected, rtol=1e-12, atol=1e-9)


def forecasts(old, model, data):
    held = data[data.split != "train"]
    original, candidate = v1.predict(old, held), predict(model, held)
    parts = []
    for i, metric in enumerate(v1.METRICS):
        parts.append(held[["split", "seed", "repo", "day", "label_end"]].assign(
            metric=metric, actual=held[v1.LABELS[i]], ridge=original[:, i], ridge_v2=candidate[:, i],
            prior_week=(held[f"{metric}_mean_7d"] * 7).round().astype(int),
            monthly_rate=held[f"{metric}_mean_30d"] * 7))
    return pd.concat(parts, ignore_index=True)


def summarize(rows, keys, methods=METHODS):
    records = []
    for group, values in rows.groupby([*keys, "metric"], sort=False):
        identity = dict(zip([*keys, "metric"], group, strict=True))
        for method in methods:
            scores = v1.scores(values.actual.to_numpy(), values[method].to_numpy())
            records.append(dict(identity, method=method, count=len(values), **scores))
    return pd.DataFrame(records)


def original_histories(seeds, split):
    """Weekly forecast inputs from the original 210-day generator."""
    frames = []
    for seed in seeds:
        commits = synthetic_commits(seed, v1.END)
        dates = calendar(commits.day.min(), v1.END)
        daily = pd.concat([daily_counts(group, dates).assign(repo=repo)
                           for repo, group in commits.groupby("repo")], ignore_index=True)
        sample = partition(engineer(daily), seed)
        frames.append(sample.assign(split=split))
    return pd.concat(frames, ignore_index=True)


def replication(old, model):
    """Post-fit check with unseen seeds from the original 210-day generator."""
    data = original_histories(range(v1.SEED + 1, v1.SEED + 6), "repeat")
    if len(data) != 225:
        raise ValueError("Incomplete replication")
    return forecasts(old, model, data)


def save_or_check(path, contents, create):
    if create and not path.exists():
        with path.open("xb") as stream:
            stream.write(contents)
    if path.read_bytes() != contents:
        raise ValueError(f"Mismatch in {path}. No existing file was replaced.")


def run(action):
    if action == "train-once" and RUN.exists():
        raise FileExistsError("Run reserved. Use verify without retraining.")
    old, data, meta, raw = prepare()
    if action == "prepare":
        ROOT.mkdir(exist_ok=True)
    save_or_check(ROOT / "daily.csv", raw, action == "prepare")
    save_or_check(ROOT / "design.json", v1.encode(meta), action == "prepare")
    print(meta["rows"])
    if action == "prepare":
        print("Verified baseline, inputs and chronological partitions. No fit.")
        return
    train = action == "train-once"
    if train:
        fit_once(data, meta, RUN)
    model = json.loads((RUN / "model.json").read_bytes())
    if any(model[key] != val for key, val in meta.items()):
        raise ValueError("Model belongs to another experiment")
    rows = forecasts(old, model, data)
    summary = summarize(rows, ["split"])
    for name, values in [("predictions", rows), ("metrics", summary),
                         ("repositories", summarize(rows, ["split", "repo"])),
                         ("histories", summarize(rows, ["split", "seed"]))]:
        save_or_check(RUN / f"{name}.csv", values.to_csv(index=False, lineterminator="\n").encode(), train)
    extra = replication(old, model)
    combined = pd.concat([rows, extra], ignore_index=True)
    summary = summarize(combined, ["split"])
    repos = summarize(combined, ["split", "repo"])
    create = train or action == "report"
    for name, values in [("replication", extra), ("all_metrics", summary), ("all_repos", repos)]:
        save_or_check(RUN / f"{name}.csv", values.to_csv(index=False, lineterminator="\n").encode(), create)
    save_or_check(RUN / "report.html", render(summary, repos), create)
    for split, group in summary.groupby("split", sort=False):
        print(f"\n{split} MAE")
        print(group.pivot(index="metric", columns="method", values="mae").round(2).to_string())
    print("Saved one new model." if train else "Verified without fitting.")
    print(RUN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "train-once", "verify", "report"))
    run(parser.parse_args().action)
