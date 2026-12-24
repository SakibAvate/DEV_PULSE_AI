"""Create immutable synthetic snapshots and check them against a fresh build."""

import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from importlib.metadata import version

import numpy as np
import pandas as pd

from ..seed import DAYS
from ..storage import ROOT, open_readonly
from .datasets import build
from .features import HORIZON, INPUTS, PARTITIONS, TARGETS, calendar

DIRECTORY = ROOT / "data" / "ml"


def validate(tables, end):
    commits, changes = tables["commits"], tables["file_changes"]
    lines = ["additions", "deletions"]
    expected = commits.set_index("commit_id")[lines].sort_index()
    if not expected.index.is_unique:
        raise ValueError("Duplicate commit ID")
    if changes.duplicated(["commit_id", "path"]).any() or (changes[lines] < 0).any().any():
        raise ValueError("Invalid file changes")
    if not changes.groupby("commit_id")[lines].sum().equals(expected):
        raise ValueError("File line counts do not match commits")

    dates = calendar(end - timedelta(days=DAYS - 1), end)
    splits = dates.set_index("day").split
    label_end = splits.index.to_series().shift(-HORIZON)
    repos = set(commits.repo)
    daily = tables["daily"]
    if (daily.duplicated(["repo", "day"]).any() or len(daily) != len(repos) * DAYS
            or set(daily.repo) != repos or not daily.day.map(splits).eq(daily.split).all()):
        raise ValueError("Incomplete daily calendar")

    for name, inputs in INPUTS.items():
        frame = tables[name]
        keys = ["repo", "day"]
        if name == "anomaly":
            keys.append("scenario")
        elif name == "file_activity":
            keys.append("path")
        values = frame[[*inputs, *TARGETS[name]]]
        if frame.duplicated(keys).any() or not np.isfinite(values.to_numpy()).all():
            raise ValueError(f"Duplicate or invalid {name} examples")
        if not frame.day.map(splits).eq(frame.split).all() or any(
            set(frame.loc[frame.split == part, "repo"]) != repos for part in PARTITIONS
        ):
            raise ValueError(f"Invalid {name} partition")
        if name != "anomaly" and (
            not frame.day.map(label_end).eq(frame.label_end).all()
            or not frame.label_end.map(splits).eq(frame.split).all()
        ):
            raise ValueError(f"Invalid or cross-partition {name} outcome")
    anomalies = tables["anomaly"]
    injected = anomalies.scenario != "original"
    if (injected & (anomalies.split == "train")).any() or not injected.eq(anomalies.y_injected).all():
        raise ValueError("Synthetic anomaly leakage or mislabeled scenario")
    if not tables["file_activity"].y_changed_7d.isin([0, 1]).all():
        raise ValueError("Invalid file outcome")


def manifest(tables, seed, end):
    return {
        "source": "synthetic", "version": 1, "seed": seed, "last_day": end.isoformat(),
        "first_day": tables["daily"].day.min(), "repositories": sorted(tables["commits"].repo.unique()),
        "packages": {p: version(p) for p in ("numpy", "pandas", "scikit-learn", "joblib", "scipy")},
        "rows": {name: len(frame) for name, frame in tables.items()},
        "partitions": {
            part: {
                "first_day": group.day.min(), "last_day": group.day.max(),
                "rows": {name: int((tables[name].split == part).sum()) for name in INPUTS},
                "injected": int(tables["anomaly"].loc[tables["anomaly"].split == part, "y_injected"].sum()),
                "changed_files": int(tables["file_activity"].loc[
                    tables["file_activity"].split == part, "y_changed_7d"].sum()),
            }
            for part, group in tables["daily"].groupby("split", sort=False)
        },
        "inputs": INPUTS, "outcomes": TARGETS,
        "notes": "Seven-day future totals and file outcomes. y_injected is for evaluation only.",
    }


def compare(path, tables, report):
    with closing(open_readonly(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
        records = db.execute("SELECT report FROM manifest").fetchall()
        if len(records) != 1 or records[0][0] != report:
            raise ValueError("Snapshot metadata differs from the requested dataset")
        for name, frame in tables.items():
            stored = pd.read_sql_query(f'SELECT * FROM "{name}" ORDER BY rowid', db)
            try:
                pd.testing.assert_frame_equal(stored, frame, check_exact=True, check_dtype=False)
            except AssertionError as error:
                raise ValueError(f"Stored {name} differs from regenerated data") from error


def snapshot(seed, end, *, create=False, directory=DIRECTORY):
    """Rebuild all rows in memory. Never replace an existing snapshot or report."""
    stem = f"synthetic-v1-{end}-{seed}"
    path = directory / f"{stem}.sqlite3"
    summary = directory / f"{stem}.json"
    if not create and not path.is_file():
        raise FileNotFoundError(f"Missing {path}. Run prepare first.")
    tables = build(seed, end)
    validate(tables, end)
    info = manifest(tables, seed, end)
    report = json.dumps(info, indent=2, allow_nan=False) + "\n"
    if summary.exists() and summary.read_bytes() != report.encode():
        raise ValueError(f"Existing report differs. Left {summary} unchanged.")
    if create and not path.exists():
        directory.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(":memory:")) as db:
            for name, frame in tables.items():
                frame.to_sql(name, db, index=False)
            db.execute("CREATE TABLE manifest (report TEXT NOT NULL)")
            db.execute("INSERT INTO manifest VALUES (?)", (report,))
            db.commit()
            payload = db.serialize()
        with path.open("xb") as handle:
            handle.write(payload)
    compare(path, tables, report)
    if create and not summary.exists():
        with summary.open("xb") as handle:
            handle.write(report.encode())
    if summary.read_bytes() != report.encode():
        raise ValueError("Report verification failed")
    return path, info
