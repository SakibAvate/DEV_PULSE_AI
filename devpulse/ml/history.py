"""Deterministic synthetic daily counts and strictly trailing forecast inputs."""

from datetime import timedelta

import numpy as np
import pandas as pd

from ..seed import PEOPLE, REPOSITORIES
from .features import HORIZON, activity_features, calendar
from .forecast import END, METRICS

TRAIN_DAYS = 730
BLOCK = 9 * HORIZON
TRAIN_END = END - timedelta(days=2 * BLOCK)
VALID_END = END - timedelta(days=BLOCK)
FIRST = TRAIN_END - timedelta(days=TRAIN_DAYS - 1)
SEEDS = range(6310, 6315)


def simulate(seed):
    """Simulate observed daily aggregates, without exposing latent demand to predictors."""
    rng = np.random.default_rng(seed)
    dates = calendar(FIRST, END)
    n = len(dates)
    t = np.arange(n)
    weekdays = np.array([1, 1.14, 1.08, 1.03, .87, .33, .24])[dates.weekday]
    # Shared release pressure, slower milestones, seasonal staffing and daily surprises.
    cycle = rng.uniform(25, 30)
    ramp = .16 * np.sin(2 * np.pi * t / cycle + rng.uniform(0, 2 * np.pi))
    staffing = .09 * np.sin(2 * np.pi * t / 365 + rng.uniform(0, 2 * np.pi))
    workload = (.85 + .23 * t / n + ramp + staffing) * weekdays * rng.uniform(.74, 1.26, n)
    frames = []
    for repo, _, volume, _ in REPOSITORIES:
        # Each team has a different release calendar and occasional short pauses.
        phase = (t + rng.integers(28)) % 28
        release = np.where(phase >= 24, 1.23, np.where(phase < 3, .8, 1.))
        for start in rng.integers(0, n, size=6):
            release[start:start + 3] *= .55
        count = np.rint(volume * workload * release * rng.uniform(.6, 1.4, n)).astype(int)
        # Daily totals from individual commit sizes and contributor selections.
        day = np.repeat(t, count)
        authors = rng.integers(0, len(PEOPLE), len(day))
        unique_days = np.unique(day * len(PEOPLE) + authors) // len(PEOPLE)
        additions = rng.exponential(54, len(day)).astype(int) + 1
        deletions = rng.exponential(21, len(day)).astype(int)
        frames.append(pd.DataFrame({
            "day": dates.day, "repo": repo, "commits": count,
            "contributors": np.bincount(unique_days, minlength=n),
            "additions": np.bincount(day, additions, minlength=n).astype(int),
            "deletions": np.bincount(day, deletions, minlength=n).astype(int),
        }))
    result = pd.concat(frames, ignore_index=True)
    result["churn"] = result.additions + result.deletions
    return result


def engineer(daily, *, inference=False):
    """Cutoff t uses only complete observations through t for all five repositories."""
    dates = calendar(daily.day.min(), daily.day.max())
    # Generate every valid horizon first, then assign partitions by outcome dates.
    dates["split"] = "all"
    frames = []
    for repo, data in daily.groupby("repo"):
        data = data.sort_values("day").reset_index(drop=True)
        if not data.day.equals(dates.day):
            raise ValueError(f"Incomplete or duplicate daily history for {repo}")
        base = dates.join(data[[*METRICS, "contributors"]])
        activity = activity_features(base, inference=inference)
        scale = (data.commits.rolling(56).sum() / 8).clip(lower=1)
        new = {"weekly_scale": scale}
        for col in ("commits", "additions", "deletions", "contributors"):
            week = data[col].rolling(7).sum()
            for days in (7, 14, 28, 56):
                new[f"x_{col}_{days}"] = data[col].rolling(days).mean() * 7 / scale
            new[f"x_{col}_delta"] = (week - week.shift(7)) / scale
            new[f"x_{col}_volatility"] = week.rolling(28).std() / scale
            new[f"x_{col}_cycle"] = week.shift(21) / scale
        frames.append(activity.join(pd.DataFrame(new)).loc[55:].assign(repo=repo))
    out = pd.concat(frames, ignore_index=True)
    for key in ("7", "14", "28", "delta", "cycle"):
        name = "x_commits_" + key
        out["x_shared_" + key] = out.groupby("day")[name].transform("mean")
    return out.sort_values(["day", "repo"]).reset_index(drop=True)


def partition(frame, seed):
    """Daily training, then weekly rolling origins without overlapping outcomes."""
    cuts = pd.to_datetime(frame.day)
    train = frame.label_end <= TRAIN_END.isoformat()
    weekly = (pd.Timestamp(END) - cuts).dt.days % HORIZON == 0
    valid = weekly & (frame.day >= TRAIN_END.isoformat()) & (frame.label_end <= VALID_END.isoformat())
    test = weekly & (frame.day >= VALID_END.isoformat())
    if seed != SEEDS[0]:
        train = valid = pd.Series(False, index=frame.index)
    split = np.select([train, valid, test], ["train", "validation", "fresh"], default="drop")
    return frame.assign(split=split, seed=seed).loc[split != "drop"]
