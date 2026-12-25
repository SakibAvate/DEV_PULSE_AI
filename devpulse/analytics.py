"""Compute daily and period totals from the read-only Git sample."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

from .storage import metadata

WINDOWS = (7, 14, 30, 90)
REVIEW_BOUNDS = (60, 240, 720, 1440)

COMMITS = """
    SELECT repo_id, substr(committed_at, 1, 10) AS day, count(*) AS commits,
           sum(additions) AS additions, sum(deletions) AS deletions
    FROM commits
    WHERE committed_at >= :start AND committed_at < :stop
      AND (:repo IS NULL OR repo_id = :repo)
    GROUP BY repo_id, day
"""
MERGES = """
    SELECT repo_id, substr(ended_at, 1, 10) AS day, count(*) AS merged
    FROM pull_requests
    WHERE state = 'merged' AND ended_at >= :start AND ended_at < :stop
      AND (:repo IS NULL OR repo_id = :repo)
    GROUP BY repo_id, day
"""
REVIEWS = """
    WITH first_review AS (
        SELECT pr_id, min(reviewed_at) AS event_at FROM reviews GROUP BY pr_id
    )
    SELECT p.id AS pr, p.repo_id, r.name AS repo, p.title, c.name AS author,
           p.opened_at, f.event_at, p.state,
           (unixepoch(f.event_at) - unixepoch(p.opened_at)) / 60.0 AS minutes
    FROM first_review f JOIN pull_requests p ON p.id = f.pr_id
    JOIN repositories r ON r.id = p.repo_id
    JOIN contributors c ON c.id = p.author_id
    WHERE f.event_at >= :start AND f.event_at < :stop
      AND (:repo IS NULL OR p.repo_id = :repo)
    ORDER BY f.event_at DESC, p.id DESC
"""
DEPLOYS = """
    SELECT d.id, d.pr_id AS pr, p.repo_id, r.name AS repo, p.title,
           d.deployed_at AS event_at, d.status
    FROM deployments d JOIN pull_requests p ON p.id = d.pr_id
    JOIN repositories r ON r.id = p.repo_id
    WHERE d.deployed_at >= :start AND d.deployed_at < :stop
      AND (:repo IS NULL OR p.repo_id = :repo)
    ORDER BY d.deployed_at DESC, d.id DESC
"""


@dataclass
class Metrics:
    commits: int = 0
    additions: int = 0
    deletions: int = 0
    merged: int = 0
    successful: int = 0
    failed: int = 0
    reviews: list[float] = field(default_factory=list)

    def as_dict(self):
        return {
            "commits": self.commits, "additions": self.additions, "deletions": self.deletions,
            "merged": self.merged, "deployments": self.successful + self.failed,
            "successful": self.successful, "failed": self.failed,
            "reviewed": len(self.reviews),
            "review_minutes": median(self.reviews) if self.reviews else None,
        }


def report(db, view="overview", days=30, repo="all", *, previous_period=False):
    if days not in WINDOWS:
        raise ValueError("Choose a period of 7, 14, 30, or 90 days.")
    repos = [dict(r) for r in db.execute("SELECT id, name, language FROM repositories ORDER BY id")]
    repo_ids = {r["name"]: r["id"] for r in repos}
    if repo != "all" and repo not in repo_ids:
        raise ValueError("Unknown repository.")
    info = metadata(db)
    stop = date.fromisoformat(info["last_day"]) + timedelta(days=1)
    start = stop - timedelta(days=days)
    prior = start - timedelta(days=days)
    if prior.isoformat() < info["first_day"]:
        raise ValueError("Not enough sample history for this comparison.")
    result = {
        "synthetic": True, "days": days, "repo": repo, "repositories": repos,
        "start": start.isoformat(), "end": info["last_day"], "previous_start": prior.isoformat(),
    }
    params = {"repo": repo_ids.get(repo), "start": start.isoformat(), "stop": stop.isoformat()}
    if previous_period:
        if view not in ("reviews", "deployments"):
            raise ValueError("Previous period applies only to detail reports.")
        params.update(start=prior.isoformat(), stop=start.isoformat())
        result.update(start=prior.isoformat(), end=str(start - timedelta(days=1)))
        del result["previous_start"]
    if view in ("reviews", "deployments"):
        sql = REVIEWS if view == "reviews" else DEPLOYS
        result["rows"] = [dict(row) for row in db.execute(sql, params)]
        return result
    if view != "overview":
        raise ValueError("Unknown report.")

    current, previous = Metrics(), Metrics()
    by_repo = defaultdict(Metrics)
    daily = {(start + timedelta(days=i)).isoformat(): Metrics() for i in range(days)}
    params["start"] = prior.isoformat()

    def groups(day, repo_id):
        if day < result["start"]:
            return (previous,)
        return current, daily[day], by_repo[repo_id]

    for row in db.execute(COMMITS, params):
        for group in groups(row["day"], row["repo_id"]):
            group.commits += row["commits"]
            group.additions += row["additions"]
            group.deletions += row["deletions"]
    for row in db.execute(MERGES, params):
        for group in groups(row["day"], row["repo_id"]):
            group.merged += row["merged"]
    for row in db.execute(REVIEWS, params):
        for group in groups(row["event_at"][:10], row["repo_id"]):
            group.reviews.append(row["minutes"])
    for row in db.execute(DEPLOYS, params):
        for group in groups(row["event_at"][:10], row["repo_id"]):
            if row["status"] == "success":
                group.successful += 1
            else:
                group.failed += 1

    bands = [0] * (len(REVIEW_BOUNDS) + 1)
    for minutes in current.reviews:
        bands[sum(minutes >= bound for bound in REVIEW_BOUNDS)] += 1
    return {
        **result, "current": current.as_dict(), "previous": previous.as_dict(),
        "series": [{"date": day, **group.as_dict()} for day, group in daily.items()],
        "review_bounds_minutes": REVIEW_BOUNDS, "review_bands": bands,
        "breakdown": [
            {**r, **by_repo[r["id"]].as_dict()} for r in repos
            if repo == "all" or r["name"] == repo
        ],
    }
