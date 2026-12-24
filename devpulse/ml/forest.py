"""Single synthetic multi-output Random Forest experiment with read-only replay."""

import argparse
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from . import comparison as c
from . import forecast as v1
from .forest_report import render
from .history import SEEDS, TRAIN_END, engineer, partition, simulate

RUN = v1.DIRECTORY / "forest-632"
V2_HASH = "780f6a30d6d5a74a722753b27fcb4666befc3b71d06923136d19cc8f8889f70e"
PARAMS = dict(n_estimators=256, max_depth=10, min_samples_leaf=24, max_features=0.6,
              random_state=6320, n_jobs=1, criterion="squared_error", bootstrap=True)
NEW_CYCLES = range(6321, 6326)
NEW_ORIGINAL = range(8431, 8436)
METHODS = (*c.METHODS, "forest")


def csv(frame):
    return frame.to_csv(index=False, lineterminator="\n").encode()


def inputs():
    old, frame, meta, daily = c.prepare()
    c.save_or_check(c.ROOT / "daily.csv", daily, False)
    c.save_or_check(c.ROOT / "design.json", v1.encode(meta), False)
    raw = (c.RUN / "model.json").read_bytes()
    if c.digest(raw) != V2_HASH:
        raise ValueError("Ridge v2 model changed")
    v2 = json.loads(raw)
    repeat = c.original_histories(range(v1.SEED + 1, v1.SEED + 6), "repeat")
    held = frame[frame.split != "train"]
    for name, sample in (("predictions", held), ("replication", repeat)):
        c.save_or_check(c.RUN / f"{name}.csv", csv(c.forecasts(old, v2, sample)), False)

    cycles = pd.concat([partition(engineer(simulate(seed)), seed) for seed in NEW_CYCLES])
    original = c.original_histories(NEW_ORIGINAL, "new_original")
    evaluation = pd.concat([held, repeat, cycles.assign(split="new_cycles"), original],
                           ignore_index=True)
    expected = {"original": 125, "validation": 45, "fresh": 225, "repeat": 225,
                "new_cycles": 225, "new_original": 225}
    if evaluation.split.value_counts().to_dict() != expected or evaluation.duplicated(
            ["seed", "repo", "day"]).any():
        raise ValueError("Unexpected evaluation cutoffs")
    train = frame.loc[frame.split == "train"]
    if (set(train.seed) != {SEEDS[0]} or train.label_end.max() != str(TRAIN_END)
            or len(train) != 3340 or not all(k.startswith("x_") for k in meta["features"])):
        raise ValueError("Unexpected training data")
    design = {
        "model": "RandomForestRegressor", "parameters": PARAMS, "source": "synthetic",
        "features": meta["features"], "targets": v1.LABELS, "scale": meta["scale"],
        "training_rows": len(train), "train_end": str(TRAIN_END), "training_seed": SEEDS[0],
        "training_sha256": c.digest(csv(train)), "evaluation_sha256": c.digest(csv(evaluation)),
        "new_cycles": list(NEW_CYCLES), "new_original": list(NEW_ORIGINAL),
        "cutoffs": expected, "ridge_sha256": c.BASE_HASH, "ridge_v2_sha256": V2_HASH,
        "packages": meta["packages"],
    }
    return train, evaluation, design, c.forecasts(old, v2, evaluation)


def targets(train):
    # Put the four outputs on comparable scales for the shared split criterion.
    relative = train[v1.LABELS].to_numpy(dtype=float) / train[["weekly_scale"]].to_numpy()
    std = relative.std(axis=0)
    if not np.isfinite(relative).all() or (std <= 0).any():
        raise ValueError("Invalid training targets")
    return relative / std, std


def fit_once(train, evaluation, design, folder):
    x = train[design["features"]].to_numpy(dtype=np.float32)
    y, scale = targets(train)
    model = RandomForestRegressor(**PARAMS)
    folder.mkdir(exist_ok=False)
    model.fit(x, y)

    path = folder / "forest.npz"
    save_trees(model, path, scale)
    expected = model.predict(evaluation[design["features"]].to_numpy(dtype=np.float32))
    expected = expected * scale * evaluation[["weekly_scale"]].to_numpy()
    with (folder / "reference.npy").open("xb") as output:
        np.save(output, expected, allow_pickle=False)
    details = dict(design, model_sha256=c.digest(path.read_bytes()),
                   reference_sha256=c.digest((folder / "reference.npy").read_bytes()),
                   target_scale=scale.tolist())
    c.save_or_check(folder / "model.json", v1.encode(details), True)


def save_trees(model, path, scale, *, class_probabilities=False):
    """Export numeric state for a multi-output regressor or single-label classifier."""
    trees = [item.tree_ for item in model.estimators_]
    starts = np.cumsum([0] + [tree.node_count for tree in trees[:-1]])

    def joined(field):
        return np.concatenate([getattr(tree, field) for tree in trees])

    values = joined("value").reshape(-1, len(scale))
    if class_probabilities:
        values = values / values.sum(axis=1, keepdims=True)
    with path.open("xb") as output:
        np.savez_compressed(output, roots=starts, feature=joined("feature"),
                            threshold=joined("threshold"), left=joined("children_left"),
                            right=joined("children_right"), target_scale=scale,
                            values=values)


def predict(arrays, x, *, max_depth=PARAMS["max_depth"]):
    """Follow local child indexes from each root. Match sklearn's float32 inputs."""
    x = np.asarray(x, dtype=np.float32)
    if not np.isfinite(x).all():
        raise ValueError("Non-finite forecast input")
    roots = arrays["roots"]
    nodes = np.broadcast_to(roots, (len(x), len(roots))).copy()
    for _ in range(max_depth + 1):
        rows, trees = np.nonzero(arrays["left"][nodes] != -1)
        if len(rows) == 0:
            return arrays["values"][nodes].mean(axis=1) * arrays["target_scale"]
        current = nodes[rows, trees]
        left = x[rows, arrays["feature"][current]] <= arrays["threshold"][current]
        child = np.where(left, arrays["left"][current], arrays["right"][current])
        nodes[rows, trees] = roots[trees] + child
    raise ValueError("Unexpected forest depth")


def replay(folder, design, evaluation):
    meta = json.loads((folder / "model.json").read_bytes())
    if any(meta.get(key) != value for key, value in design.items()):
        raise ValueError("Forest metadata differs from the verified design")
    path = folder / "forest.npz"
    reference = folder / "reference.npy"
    if (c.digest(path.read_bytes()) != meta["model_sha256"] or
            c.digest(reference.read_bytes()) != meta["reference_sha256"]):
        raise ValueError("Saved forest or reference predictions changed")
    with np.load(path, allow_pickle=False) as saved:
        arrays = dict(saved)
    scaled = predict(arrays, evaluation[design["features"]])
    values = scaled * evaluation[["weekly_scale"]].to_numpy()
    np.testing.assert_allclose(values, np.load(reference, allow_pickle=False), rtol=1e-12, atol=1e-9)
    return values


def run(action):
    if action == "train-once" and RUN.exists():
        raise FileExistsError("Run reserved. Use verify without retraining.")
    train, evaluation, design, rows = inputs()
    if action == "check":
        print("Verified both baselines and data. No fit.", design["cutoffs"])
        return
    if action == "train-once":
        fit_once(train, evaluation, design, RUN)
    values = replay(RUN, design, evaluation)
    # forecasts() stacks one full block per target in the declared outcome order.
    rows["forest"] = values.T.ravel()
    new = rows[rows.split.isin(["new_cycles", "new_original"])]
    pooled = pd.concat([rows, new.assign(split="combined_new")], ignore_index=True)
    scores = c.summarize(pooled, ["split"], METHODS)
    repos = c.summarize(rows, ["split", "repo"], METHODS)
    create = action in ("train-once", "report")
    for name, data in [("predictions", rows), ("metrics", scores), ("repositories", repos)]:
        c.save_or_check(RUN / f"{name}.csv", csv(data), create)
    c.save_or_check(RUN / "report.html", render(scores, repos, new), create)
    print(scores.pivot(index=["split", "metric"], columns="method", values="mae").round(2).to_string())
    print("Single forest fitted." if action == "train-once" else "Verified without training.")
    print(RUN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "train-once", "report", "verify"))
    run(parser.parse_args().action)
