"""One fixed, multi-output Ridge fit on the verified Module 6.2 synthetic activity data."""

import argparse
import hashlib
import json
from contextlib import closing
from datetime import date

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from ..storage import open_readonly
from .features import HORIZON, INPUTS, TARGETS
from .forecast_report import render
from .pipeline import DIRECTORY, snapshot

SEED = 8421
END = date(2026, 12, 22)
OUTPUT = DIRECTORY / f"ridge-v1-{END}-{SEED}"
COLUMNS = list(INPUTS["activity"])
LABELS = list(TARGETS["activity"])
METRICS = [name.removeprefix("y_").removesuffix("_7d") for name in LABELS]
METHODS = ("ridge", "prior_week", "monthly_rate")


def verified_data():
    path, info = snapshot(SEED, END)
    with closing(open_readonly(path)) as db:
        frame = pd.read_sql_query("SELECT * FROM activity ORDER BY day, repo", db)
    provenance = {
        "source": info["source"], "snapshot": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "packages": info["packages"], "features": COLUMNS, "targets": LABELS,
        "horizon_days": HORIZON, "alpha": 1.0, "solver": "svd",
        "train_rows": int((frame.split == "train").sum()),
        "last_train_outcome": frame.loc[frame.split == "train", "label_end"].max(),
    }
    return frame, provenance


def predict(model, frame):
    """Replay saved parameters without deserializing executable Python objects."""
    if model["features"] != COLUMNS or model["targets"] != LABELS:
        raise ValueError("Unexpected feature or outcome order")
    x = frame[COLUMNS].to_numpy(dtype=float)
    z = (x - model["mean"]) / model["scale"]
    values = z @ np.asarray(model["weights"]).T + model["intercept"]
    if values.shape != (len(frame), len(LABELS)) or not np.isfinite(values).all():
        raise ValueError("Invalid forecast")
    return values


def train_once(frame, provenance, folder):
    """Reserve the run before fitting. Never refit or overwrite an existing run."""
    train = frame.loc[frame.split == "train"]
    x = train[COLUMNS].to_numpy(dtype=float)
    y = train[LABELS].to_numpy(dtype=float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1
    normalized = (x - mean) / scale
    estimator = Ridge(alpha=provenance["alpha"], solver=provenance["solver"])
    folder.mkdir(exist_ok=False)
    estimator.fit(normalized, y)
    model = dict(provenance, mean=mean.tolist(), scale=scale.tolist(),
                 weights=estimator.coef_.tolist(), intercept=estimator.intercept_.tolist())
    path = folder / "model.json"
    path.write_bytes(encode(model))
    restored = json.loads(path.read_bytes())
    full = (frame[COLUMNS].to_numpy(dtype=float) - mean) / scale
    np.testing.assert_allclose(predict(restored, frame), estimator.predict(full), atol=1e-9, rtol=1e-12)


def encode(data):
    return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()


def predictions(model, frame):
    """One forecast per repo, cutoff and target. Baselines use the same cutoff."""
    held = frame.loc[frame.split.isin(["validation", "test"])]
    ridge = predict(model, held)
    parts = []
    for i, metric in enumerate(METRICS):
        parts.append(held[["split", "repo", "day", "label_end"]].assign(
            metric=metric, actual=held[LABELS[i]], ridge=ridge[:, i],
            prior_week=(held[f"{metric}_mean_7d"] * HORIZON).round().astype(int),
            monthly_rate=held[f"{metric}_mean_30d"] * HORIZON,
        ))
    return pd.concat(parts, ignore_index=True)


def scores(actual, predicted):
    total = np.abs(actual).sum()
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(root_mean_squared_error(actual, predicted)),
        "r2": float(r2_score(actual, predicted)) if np.ptp(actual) else None,
        "wape_pct": float(100 * np.abs(actual - predicted).sum() / total) if total else None,
    }


def summarize(rows):
    result = {}
    for metric, group in rows.groupby("metric", sort=False):
        actual = group.actual.to_numpy()
        result[metric] = {method: scores(actual, group[method].to_numpy()) for method in METHODS}
    return result


def evaluate(rows):
    report = {}
    for split, group in rows.groupby("split", sort=False):
        report[split] = {
            "first_cutoff": group.day.min(), "last_cutoff": group.day.max(),
            "last_outcome": group.label_end.max(),
            "origins": len(group.drop_duplicates(["repo", "day"])),
            "pooled": summarize(group),
            "by_repo": {repo: summarize(g) for repo, g in group.groupby("repo")},
        }
    return report


def run(train=False, publish_report=False):
    model_file = OUTPUT / "model.json"
    if train and OUTPUT.exists():
        raise FileExistsError("Ridge run already exists. Use 'verify' to evaluate without fitting.")
    if not train and not model_file.is_file():
        raise FileNotFoundError("No saved Ridge model for this snapshot.")
    frame, provenance = verified_data()
    if train:
        train_once(frame, provenance, OUTPUT)
    model = json.loads(model_file.read_bytes())
    if any(model.get(k) != value for k, value in provenance.items()):
        raise ValueError("Model and verified dataset metadata differ")
    rows = predictions(model, frame)
    report = evaluate(rows)
    artifacts = {
        "metrics.json": encode({"model_sha256": hashlib.sha256(model_file.read_bytes()).hexdigest(),
                                "data": provenance, "results": report}),
        "predictions.csv": rows.to_csv(index=False, lineterminator="\n").encode(),
        "report.html": render(provenance, report, rows),
    }
    for name, contents in artifacts.items():
        path = OUTPUT / name
        if train or (publish_report and name == "report.html" and not path.exists()):
            with path.open("xb") as stream:
                stream.write(contents)
        if path.read_bytes() != contents:
            raise ValueError(f"Saved {name} differs from replay")
    for split, group in report.items():
        print(f"\n{split.upper()} ({group['origins']} forecasts per target)")
        print("Target       Ridge MAE      RMSE      R2    WAPE    Week MAE   30d MAE")
        for target, result in group["pooled"].items():
            m = result["ridge"]
            print(f"{target:<12} {m['mae']:9.2f} {m['rmse']:9.2f} {m['r2']:7.3f} "
                  f"{m['wape_pct']:6.1f}% {result['prior_week']['mae']:10.2f} "
                  f"{result['monthly_rate']['mae']:9.2f}")
    print("Saved one synthetic Ridge model." if train else "Verified saved results without training.")
    print(OUTPUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "report", "train-once"))
    args = parser.parse_args()
    try:
        run(train=args.action == "train-once", publish_report=args.action == "report")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
