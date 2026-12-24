"""One synthetic Isolation Forest fit, independent threshold calibration and replay."""

import argparse
import hashlib
import json
from contextlib import closing
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from ..seed import DAYS, SEED
from ..storage import open_readonly
from .datasets import synthetic_commits
from .features import COUNTS, anomaly_features, calendar, daily_counts
from .isolation_report import render
from .pipeline import DIRECTORY, snapshot

END = date(2026, 12, 22)
RUN = DIRECTORY / "isolation-64"
EXTRA = range(6401, 6406)
PARAMS = dict(n_estimators=256, max_samples=256, contamination="auto", max_features=1.0,
              random_state=6400, bootstrap=False, n_jobs=1)
FALSE_ALARM_BUDGET = .05


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode()


def features(frame, daily):
    """Compare each observation with its own repository's strictly prior history."""
    history = daily.sort_values(["repo", "day"]).copy()
    for col in COUNTS:
        history[col] = history.groupby(["repo", "weekday"])[col].transform(
            lambda s: s.shift(1).rolling(4).mean())
    same_day = history.set_index(["repo", "day"]).reindex(
        pd.MultiIndex.from_frame(frame[["repo", "day"]]))
    values = {}
    for col in COUNTS:
        observed = np.log1p(frame[col].to_numpy())
        for days in (7, 30):
            values[f"{col}_vs_{days}d"] = observed - np.log1p(frame[f"{col}_mean_{days}d"].to_numpy())
        values[f"{col}_vs_weekday"] = observed - np.log1p(same_day[col].to_numpy())
    for a, b in (("commits", "contributors"), ("churn", "commits")):
        values[f"{a}_per_{b}"] = np.log1p(frame[a].to_numpy() / frame[b].clip(lower=1).to_numpy())
    result = pd.DataFrame(values, index=frame.index, dtype=np.float32)
    if not np.isfinite(result.to_numpy()).all():
        raise ValueError("Invalid or incomplete activity history")
    return result


def milder(test):
    """Paired follow-up at reduced severity, reusing the same unmodified controls."""
    base = test[test.scenario == "original"].set_index(["repo", "day"])
    out = test.copy()
    for scenario in ("burst", "large_diff", "quiet"):
        mask = test.scenario == scenario
        keys = pd.MultiIndex.from_frame(test.loc[mask, ["repo", "day"]])
        altered = base.reindex(keys)[list(COUNTS)].copy()
        if scenario == "burst":
            altered[["commits", "additions", "deletions"]] *= 2
        elif scenario == "large_diff":
            altered["additions"] += 500
            altered["deletions"] += 200
        else:
            altered = altered // 2
            altered.loc[altered.commits == 0, :] = 0
            altered.loc[altered.commits > 0, "contributors"] = altered.contributors.clip(lower=1)
        altered["churn"] = altered.additions + altered.deletions
        out.loc[mask, list(COUNTS)] = altered.to_numpy()
    return out.assign(split="milder")


def inputs():
    path, info = snapshot(SEED, END)
    with closing(open_readonly(path)) as db:
        base = pd.read_sql_query("SELECT * FROM anomaly ORDER BY rowid", db)
        daily = pd.read_sql_query("SELECT * FROM daily ORDER BY repo, day", db)
    expected = {"train": 585, "validation": 250, "test": 260}
    if base.split.value_counts().to_dict() != expected:
        raise ValueError("Incorrect anomaly partition sizes")
    train = base[base.split == "train"]
    if train.y_injected.any() or not train.scenario.eq("original").all():
        raise ValueError("Injected training examples")
    primary = pd.concat([base, milder(base[base.split == "test"])], ignore_index=True)
    frames, matrices = [primary.assign(seed=SEED)], [features(primary, daily)]
    dates = calendar(END - timedelta(days=DAYS - 1), END)
    for seed in EXTRA:
        commits = synthetic_commits(seed, END)
        for repo, group in commits.groupby("repo"):
            counts = daily_counts(group, dates).assign(repo=repo)
            examples = anomaly_features(counts)
            test = examples[examples.split == "test"].assign(seed=seed, split="additional")
            frames.append(test)
            matrices.append(features(test, counts))
    rows = pd.concat(frames, ignore_index=True)
    x = pd.concat(matrices, ignore_index=True)
    design = {
        "model": "IsolationForest", "parameters": PARAMS, "features": list(x.columns),
        "source": info["source"], "seed": SEED, "additional_seeds": list(EXTRA),
        "snapshot_sha256": digest(path.read_bytes()), "feature_sha256": digest(x.to_numpy().tobytes()),
        "training_rows": len(train), "last_training_day": train.day.max(),
        "validation_false_alarm_budget": FALSE_ALARM_BUDGET, "packages": info["packages"],
    }
    return rows, x.to_numpy(), design


def cutoff(rows, scores):
    """Strictly exceed the order statistic, allowing at most floor(5% * n) alerts."""
    controls = (rows.split == "validation") & (rows.scenario == "original")
    normal = np.asarray(scores)[controls.to_numpy()]
    if not len(normal) or not np.isfinite(normal).all():
        raise ValueError("Missing validation controls")
    rank = int(len(normal) * FALSE_ALARM_BUDGET)
    return float(np.sort(normal)[::-1][rank])


def correction(counts):
    """Isolation Forest's expected remaining path length in a non-singleton leaf."""
    n = np.asarray(counts, dtype=float)
    large = np.maximum(n, 3)
    approx = 2 * (np.log(large - 1) + np.euler_gamma) - 2 * (large - 1) / large
    return np.where(n <= 1, 0., np.where(n == 2, 1., approx))


def save_forest(model, path):
    """Store numeric tree state with absolute child indexes, no pickled Python objects."""
    trees = [estimator.tree_ for estimator in model.estimators_]
    roots = np.cumsum([0] + [tree.node_count for tree in trees[:-1]])
    links = []
    for root, tree in zip(roots, trees, strict=True):
        children = np.column_stack([tree.children_left, tree.children_right])
        # Leaves point to themselves for the remainder of the bounded traversal.
        links.append(root + np.where(children < 0, np.arange(tree.node_count)[:, None], children))
    with path.open("xb") as stream:
        np.savez_compressed(stream, roots=roots, children=np.concatenate(links),
                            feature=np.concatenate([t.feature for t in trees]),
                            threshold=np.concatenate([t.threshold for t in trees]),
                            size=np.concatenate([t.n_node_samples for t in trees]))


def score(arrays, x):
    """Larger positive scores indicate shorter isolation paths."""
    x = np.asarray(x, dtype=np.float32)
    nodes = np.broadcast_to(arrays["roots"], (len(x), len(arrays["roots"]))).copy()
    depth = np.zeros_like(nodes)
    for _ in range(int(np.ceil(np.log2(PARAMS["max_samples"])))):
        columns = arrays["feature"][nodes]
        right = x[np.arange(len(x))[:, None], columns.clip(min=0)] > arrays["threshold"][nodes]
        depth += columns >= 0
        nodes = arrays["children"][nodes, right.astype(int)]
    if (arrays["feature"][nodes] >= 0).any():
        raise ValueError("Tree depth exceeds the configured limit")
    lengths = depth + correction(arrays["size"][nodes])
    return np.exp2(-lengths.mean(axis=1) / correction(PARAMS["max_samples"]))


def fit_once(rows, x, design, folder):
    train = rows.split.eq("train").to_numpy()
    if train.sum() != 585 or not rows.loc[train, "scenario"].eq("original").all():
        raise ValueError("Expected only original training days")
    estimator = IsolationForest(**PARAMS)
    folder.mkdir(exist_ok=False)
    estimator.fit(x[train])
    path = folder / "forest.npz"
    save_forest(estimator, path)
    reference = -estimator.score_samples(x)
    threshold = cutoff(rows, reference)
    with (folder / "reference.npy").open("xb") as stream:
        np.save(stream, reference, allow_pickle=False)
    model = dict(design, threshold=threshold, forest_sha256=digest(path.read_bytes()),
                 scores_sha256=digest((folder / "reference.npy").read_bytes()))
    with (folder / "model.json").open("xb") as stream:
        stream.write(encode(model))


def replay(rows, x, design, folder):
    model = json.loads((folder / "model.json").read_bytes())
    if any(model.get(k) != v for k, v in design.items()):
        raise ValueError("Isolation Forest design changed")
    path, saved = folder / "forest.npz", folder / "reference.npy"
    if digest(path.read_bytes()) != model["forest_sha256"] or digest(saved.read_bytes()) != model["scores_sha256"]:
        raise ValueError("Forest or reference scores changed")
    with np.load(path, allow_pickle=False) as arrays:
        calculated = score(dict(arrays), x)
    reference = np.load(saved, allow_pickle=False)
    np.testing.assert_allclose(calculated, reference, rtol=1e-12, atol=1e-12)
    if cutoff(rows, reference) != model["threshold"]:
        raise ValueError("Calibration threshold changed")
    # Use the exact sklearn scores for strict comparisons at the calibration boundary.
    return reference, model["threshold"]


def summarize(group):
    actual = group.y_injected.astype(bool)
    flagged = group.flagged.astype(bool)
    tp, fp = int((actual & flagged).sum()), int((~actual & flagged).sum())
    tn, fn = int((~actual & ~flagged).sum()), int((actual & ~flagged).sum())
    cases = {name: {"detected": int(g.flagged.sum()), "total": len(g)}
             for name, g in group[actual].groupby("scenario")}
    return dict(tp=tp, fp=fp, tn=tn, fn=fn, precision=tp / max(1, tp + fp),
                recall=tp / max(1, tp + fn), f1=2 * tp / max(1, 2 * tp + fp + fn),
                false_positive_rate=fp / max(1, fp + tn), scenarios=cases)


def evaluate(rows, scores, threshold):
    result = rows.assign(score=scores, flagged=scores > threshold)
    held = result[result.split != "train"]
    metrics = {}
    for name, group in held.groupby("split", sort=False):
        metrics[name] = dict(summarize(group), repositories={
            repo: summarize(part) for repo, part in group.groupby("repo")})
    return held, metrics


def run(action):
    if action == "train-once" and RUN.exists():
        raise FileExistsError("Run reserved. Use verify without training.")
    rows, x, design = inputs()
    if action == "check":
        print(rows.groupby(["split", "scenario"]).size().unstack(fill_value=0))
        print("Verified inputs without training.", x.shape)
        return
    if action == "train-once":
        fit_once(rows, x, design, RUN)
    scores, threshold = replay(rows, x, design, RUN)
    held, metrics = evaluate(rows, scores, threshold)
    artifacts = {"metrics.json": encode(dict(threshold=threshold, results=metrics)),
                 "report.html": render(held, metrics, threshold),
                 "predictions.csv": held.to_csv(index=False, lineterminator="\n").encode()}
    for name, contents in artifacts.items():
        path = RUN / name
        if action in ("train-once", "report") and not path.exists():
            with path.open("xb") as stream:
                stream.write(contents)
        if path.read_bytes() != contents:
            raise ValueError(f"Evaluation mismatch in {path}")
    print("Threshold", threshold)
    for name, values in metrics.items():
        print(name, {k: v for k, v in values.items() if k != "repositories"})
    print("One forest fitted." if action == "train-once" else "Verified without training.")
    print(RUN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "train-once", "report", "verify"))
    run(parser.parse_args().action)
