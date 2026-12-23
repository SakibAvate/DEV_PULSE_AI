"""Generate a deterministic sample ending on a completed UTC day."""

import argparse
import math
import random
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from .storage import DEFAULT_DB, SCHEMA, VERSION, existing_dataset, metadata

SEED = 8421
DAYS = 210
REPOSITORIES = [
    ("core-api", "Python", 18, ["request validation", "batch imports", "API pagination"]),
    ("web-app", "TypeScript", 16, ["the search panel", "dashboard filters", "form validation"]),
    ("mobile", "Swift", 10, ["offline sync", "push alerts", "the login screen"]),
    ("data-pipeline", "Go", 9, ["event ingestion", "stream retries", "job scheduling"]),
    ("infra", "HCL", 6, ["staging builds", "deployment logs", "cache invalidation"]),
]
PEOPLE = [
    "Mira Chen", "Alex Rivera", "Noah Park", "Aisha Khan", "Sam Carter", "Leila Ahmed",
    "Ravi Shah", "Sofia Silva", "Jordan Kim", "Ada Okafor", "Emil Meyer", "Priya Das",
]
CHANGES = [
    "Add tests for", "Improve", "Simplify", "Document", "Fix edge cases in",
    "Update", "Add metrics for", "Refactor", "Reduce latency in",
]


def timestamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def populate(db: sqlite3.Connection, seed: int, as_of: date) -> None:
    rng = random.Random(seed)
    first_day = as_of - timedelta(days=DAYS - 1)
    cutoff = datetime.combine(as_of + timedelta(days=1), time.min, UTC)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    db.execute("INSERT INTO dataset VALUES (1, ?, ?, ?, ?)",
               (VERSION, seed, first_day.isoformat(), as_of.isoformat()))
    db.executemany("INSERT INTO repositories VALUES (?, ?, ?)",
                   [(i, repo[0], repo[1]) for i, repo in enumerate(REPOSITORIES, 1)])
    db.executemany("INSERT INTO contributors VALUES (?, ?)", enumerate(PEOPLE, 1))
    for index in range(DAYS):
        day = datetime.combine(first_day + timedelta(days=index), time.min, UTC)
        # Shared workload variation, lighter weekends, and a modest release ramp.
        progress = index / (DAYS - 1)
        load = (0.72 + 0.40 * progress + 0.12 * math.sin(index / 4)) * rng.uniform(0.72, 1.25)
        load *= [1.0, 1.14, 1.08, 1.03, 0.87, 0.33, 0.24][day.weekday()]
        for repo_id, (_, _, volume, subjects) in enumerate(REPOSITORIES, 1):
            count = round(load * volume * rng.uniform(0.6, 1.4))
            for _ in range(count):
                author = rng.randint(1, len(PEOPLE))
                committed = day + timedelta(minutes=rng.randrange(420, 1260))
                db.execute("INSERT INTO commits VALUES (NULL, ?, ?, ?, ?, ?)", (
                    repo_id, author, timestamp(committed), int(rng.expovariate(1 / 54)) + 1,
                    int(rng.expovariate(1 / 21)),
                ))
                if rng.random() < 0.28:
                    opened = committed + timedelta(minutes=rng.randint(1, 90))
                    title = f"{rng.choice(CHANGES)} {rng.choice(subjects)}"
                    add_pull_request(db, rng, repo_id, author, title, opened, cutoff, progress)


def add_pull_request(db, rng, repo_id, author, title, opened, cutoff, progress):
    # Recent PRs may still be waiting for review or for a final decision.
    delay = rng.lognormvariate(math.log(430 - 235 * progress), 1.18)
    reviewed = opened + timedelta(minutes=max(2, round(delay)))
    ended = reviewed + timedelta(minutes=rng.randint(30, 1440))
    state = "merged" if rng.random() < 0.91 else "closed"
    if rng.random() < 0.06:
        ended += timedelta(days=rng.randint(5, 30))
    if ended >= cutoff:
        state = "open"
    pr_id = db.execute("INSERT INTO pull_requests VALUES (NULL, ?, ?, ?, ?, ?, ?)", (
        repo_id, author, title, timestamp(opened), state, timestamp(ended) if state != "open" else None,
    )).lastrowid
    if reviewed < cutoff:
        reviewer = (author - 1 + rng.randint(1, len(PEOPLE) - 1)) % len(PEOPLE) + 1
        db.execute("INSERT INTO reviews VALUES (NULL, ?, ?, ?)", (pr_id, reviewer, timestamp(reviewed)))
        followup = reviewed + timedelta(minutes=rng.randint(15, 240))
        if followup < min(ended, cutoff) and rng.random() < 0.34:
            db.execute("INSERT INTO reviews VALUES (NULL, ?, ?, ?)", (pr_id, reviewer, timestamp(followup)))
    if state == "merged" and rng.random() < 0.31:
        deployed = ended + timedelta(minutes=rng.randint(5, 600))
        if deployed < cutoff:
            outcome = "success" if rng.random() < 0.94 else "failed"
            db.execute("INSERT INTO deployments VALUES (NULL, ?, ?, ?)", (pr_id, timestamp(deployed), outcome))


def initialize(path: Path = DEFAULT_DB, seed: int = SEED, as_of: date | None = None) -> dict:
    if path.exists():
        return existing_dataset(path, seed, as_of)
    end = as_of or datetime.now(UTC).date() - timedelta(days=1)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        with db:
            populate(db, seed, end)
        info = metadata(db)
        data = db.serialize()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation also protects files created during generation.
    with path.open("xb") as output:
        output.write(data)
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--as-of", type=date.fromisoformat, help="Last UTC date, YYYY-MM-DD")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    try:
        info = initialize(args.db, args.seed, args.as_of)
    except (OSError, ValueError, OverflowError, sqlite3.Error) as error:
        parser.error(str(error))
    print(f"Synthetic data ready at {args.db} ({info['first_day']} to {info['last_day']} UTC)")


if __name__ == "__main__":
    main()
