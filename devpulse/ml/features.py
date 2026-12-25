"""Features for complete UTC days. No learned transforms or fitted parameters."""

import numpy as np
import pandas as pd

LOOKBACK = 30
HORIZON = 7
PARTITIONS = ("train", "validation", "test")
COUNTS = ("commits", "additions", "deletions", "churn", "contributors")
MEANS = tuple(f"{col}_mean_{n}d" for n in (7, LOOKBACK) for col in COUNTS)
INPUTS = {
    "activity": ("weekday", *COUNTS, *MEANS, "commit_delta_7d", "churn_delta_7d"),
    "anomaly": ("weekday", *COUNTS, *MEANS),
    "file_activity": ("weekday", "touches_7d", "touches_30d", "touch_delta_7d",
                      "churn_7d", "churn_30d", "authors_30d", "days_since_change"),
}
TARGETS = {
    "activity": ("y_commits_7d", "y_additions_7d", "y_deletions_7d", "y_churn_7d"),
    "anomaly": ("y_injected",),
    "file_activity": ("y_changed_7d",),
}


def calendar(first, last):
    """All repositories use exactly the same 70/15/15 calendar boundaries."""
    days = pd.date_range(first, last, freq="D")
    positions = np.arange(len(days))
    splits = np.select([positions < len(days) * 70 // 100, positions < len(days) * 85 // 100],
                       PARTITIONS[:2], default=PARTITIONS[2])
    return pd.DataFrame({"day": days.strftime("%Y-%m-%d"), "weekday": days.day_of_week,
                         "split": splits})


def daily_counts(commits, dates):
    counts = commits.groupby("day").agg(commits=("commit_id", "size"),
                                       additions=("additions", "sum"),
                                       deletions=("deletions", "sum"),
                                       contributors=("author", "nunique"))
    counts["churn"] = counts.additions + counts.deletions
    counts = counts.reindex(dates.day, fill_value=0).reset_index(drop=True)
    return pd.concat([dates, counts], axis=1)


def forward_sum(series):
    """For an observation at end of t, include t+1 to t+7, excluding t."""
    return series.rolling(HORIZON).sum().shift(-HORIZON)


def supervised(frame, target_columns):
    # The label must be fully observed inside the same partition as the origin.
    eligible = (frame.index >= LOOKBACK - 1) & (frame.split == frame.split.shift(-HORIZON))
    result = frame.loc[eligible].copy()
    result["label_end"] = frame.day.shift(-HORIZON)[eligible]
    return result.astype({col: "int64" for col in target_columns})


def activity_features(daily, *, inference=False):
    frame = daily.copy()
    for n in (7, LOOKBACK):
        for col in COUNTS:
            frame[f"{col}_mean_{n}d"] = daily[col].rolling(n).mean()
    for col, name in (("commits", "commit_delta_7d"), ("churn", "churn_delta_7d")):
        recent = daily[col].rolling(7).sum()
        frame[name] = recent - recent.shift(7)
    if inference:
        return frame.iloc[LOOKBACK - 1:]
    for col in ("commits", "additions", "deletions", "churn"):
        frame[f"y_{col}_7d"] = forward_sum(daily[col])
    return supervised(frame, TARGETS["activity"])


def anomaly_features(daily):
    """Pair ordinary held-out days with controlled variations of the same day."""
    frame = daily.copy()
    for n in (7, LOOKBACK):
        for col in COUNTS:
            frame[f"{col}_mean_{n}d"] = daily[col].shift(1).rolling(n).mean()
    frame = frame.iloc[LOOKBACK:].copy()
    frame["scenario"] = "original"
    frame["y_injected"] = 0
    variations = [frame]
    for split in PARTITIONS[1:]:
        candidates = frame[(frame.split == split) & (frame.commits > 0)]
        for offset, scenario in enumerate(("burst", "large_diff", "quiet")):
            case = candidates.iloc[offset::5].copy()
            if scenario == "burst":
                case["commits"] *= 4
                case["additions"] *= 4
                case["deletions"] *= 4
            elif scenario == "large_diff":
                case["additions"] += 2000
                case["deletions"] += 800
            else:
                case[list(COUNTS)] = 0
            case["churn"] = case.additions + case.deletions
            case["scenario"] = scenario
            case["y_injected"] = 1
            variations.append(case)
    return pd.concat(variations, ignore_index=True)


def file_features(changes, dates, *, inference=False):
    """Build per-path histories using only files observed on or before each cutoff."""
    frames = []
    for path, group in changes.groupby("path"):
        totals = group.groupby("day").agg(touches=("commit_id", "size"), churn=("churn", "sum"))
        counts = totals.reindex(dates.day, fill_value=0).reset_index(drop=True)
        result = dates.copy()
        result["path"] = path
        for n in (7, LOOKBACK):
            result[f"touches_{n}d"] = counts.touches.rolling(n).sum()
            result[f"churn_{n}d"] = counts.churn.rolling(n).sum()
        result["touch_delta_7d"] = result.touches_7d - result.touches_7d.shift(7)
        last = result.index.to_series().where(counts.touches > 0).ffill()
        result["days_since_change"] = result.index.to_series() - last
        # Count each author once across the full window, even on repeated visits.
        touches = pd.crosstab(group.day, group.author).reindex(dates.day, fill_value=0)
        result["authors_30d"] = (touches.rolling(LOOKBACK).sum() > 0).sum(axis=1).to_numpy()
        if inference:
            eligible = result.iloc[LOOKBACK - 1:]
        else:
            result["y_changed_7d"] = (forward_sum(counts.touches) > 0).astype(int)
            eligible = supervised(result, TARGETS["file_activity"])
        frames.append(eligible[eligible.days_since_change.notna()])
    return pd.concat(frames, ignore_index=True)
