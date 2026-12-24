"""Recreate the synthetic Git sample in memory, then derive three labeled datasets."""

import random
import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pandas as pd

from ..seed import DAYS, populate
from .features import (activity_features, anomaly_features, calendar, daily_counts,
                       file_features)


def synthetic_commits(seed, end):
    # Reuse the original generator without changing the user's dashboard database.
    with closing(sqlite3.connect(":memory:")) as db:
        populate(db, seed, end)
        return pd.read_sql_query("""
            SELECT r.name AS repo, c.id AS commit_id, substr(c.committed_at, 1, 10) AS day,
                   c.author_id AS author, c.additions, c.deletions
            FROM commits c JOIN repositories r ON r.id = c.repo_id
            ORDER BY r.name, c.committed_at, c.id
        """, db)


def allocate(total, count, rng):
    """Partition a line count exactly, allowing a zero on either side of a change."""
    cuts = [0, *sorted(rng.randrange(total + 1) for _ in range(count - 1)), total]
    return [b - a for a, b in zip(cuts, cuts[1:])]


def synthetic_files(commits, seed):
    records = []
    for repo, group in commits.groupby("repo"):
        rng = random.Random(f"file-v1/{seed}/{repo}")
        # A small set of frequently edited paths and weekly changes of focus.
        paths = [f"{area}/unit_{i:02d}.txt" for area in ("src", "tests", "docs", "config")
                 for i in range(1, 13)]
        weights = [1 / (i + 1) for i in range(len(paths))]
        focus = []
        week = None
        for row in group.itertuples(index=False):
            current_week = date.fromisoformat(row.day).isocalendar()[:2]
            if week != current_week:
                week, focus = current_week, rng.sample(paths, 4)
            count = min(rng.choice((1, 1, 1, 2, 2, 3, 4)), row.additions)
            touched = []
            while len(touched) < count:
                path = rng.choice(focus) if rng.random() < .35 else rng.choices(paths, weights)[0]
                if path not in touched:
                    touched.append(path)
            additions = allocate(row.additions - count, count, rng)
            deletions = allocate(row.deletions, count, rng)
            for path, added, removed in zip(touched, additions, deletions, strict=True):
                records.append((row.commit_id, path, added + 1, removed))
    return pd.DataFrame(records, columns=["commit_id", "path", "additions", "deletions"])


def derive(commits, changes, dates):
    """Apply the same cutoffs separately within each repository."""
    files = changes.merge(commits[["commit_id", "repo", "day", "author"]],
                          on="commit_id", validate="many_to_one")
    files["churn"] = files.additions + files.deletions
    frames = {"daily": [], "activity": [], "anomaly": [], "file_activity": []}
    for repo, group in commits.groupby("repo"):
        daily = daily_counts(group, dates)
        frames["daily"].append(daily.assign(repo=repo))
        frames["activity"].append(activity_features(daily).assign(repo=repo))
        frames["anomaly"].append(anomaly_features(daily).assign(repo=repo))
        frames["file_activity"].append(file_features(files[files.repo == repo], dates).assign(repo=repo))
    return {name: pd.concat(parts, ignore_index=True) for name, parts in frames.items()}


def build(seed, end):
    dates = calendar(end - timedelta(days=DAYS - 1), end)
    commits = synthetic_commits(seed, end)
    changes = synthetic_files(commits, seed)
    return {"commits": commits, "file_changes": changes, **derive(commits, changes, dates)}
