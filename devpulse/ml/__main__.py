"""Local preparation and verification only. No model training commands."""

import argparse
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta

from ..live import GitError, collect, references
from ..seed import SEED
from ..storage import DEFAULT_DB, ROOT, metadata, open_readonly


def git_coverage(today, root):
    """Inspect only completed UTC days. Keep Git metadata in memory."""
    branch, tips, _ = references(root)
    with closing(sqlite3.connect(":memory:")) as db:
        collect(db, root, tips, today - timedelta(days=180))
        first, active, commits = db.execute("""
            SELECT min(substr(stamp,1,10)), count(DISTINCT substr(stamp,1,10)), count(*)
            FROM events WHERE stamp < ?
        """, (today.isoformat(),)).fetchone()
        changes = db.execute("""
            SELECT count(*) FROM changes JOIN events USING(oid) WHERE stamp < ?
        """, (today.isoformat(),)).fetchone()[0]
    history = (today - date.fromisoformat(first)).days if first else 0
    return dict(repo=root.name, branch=branch, through=str(today - timedelta(days=1)),
                history=history, active=active, commits=commits, changes=changes,
                minimum={"history": 90, "active": 60, "commits": 500})


def coverage(today):
    data = git_coverage(today, ROOT)
    changes = data["changes"]
    print(f"Live Git through {today - timedelta(days=1)} UTC, last 180 complete days")
    print(f"Preliminary coverage only. File changes: {changes}. No live data saved.")
    for label, k in [("History in days", "history"), ("Active days", "active"), ("Commits", "commits")]:
        value, minimum = data[k], data["minimum"][k]
        print(f"{label}: {value}/{minimum} ({'minimum met' if value >= minimum else 'insufficient'})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("coverage", help="Inspect live history in this workspace")
    for name in ("prepare", "verify"):
        sub = commands.add_parser(name, help=f"{name.capitalize()} a synthetic snapshot")
        sub.add_argument("--as-of", type=date.fromisoformat, help="Last complete day YYYY-MM-DD")
        sub.add_argument("--seed", type=int, help="Integer synthetic seed")
    args = parser.parse_args()
    today = datetime.now(UTC).date()
    try:
        if args.command == "coverage":
            coverage(today)
            return
        from .pipeline import snapshot

        end, seed = args.as_of, args.seed
        if DEFAULT_DB.exists() and (end is None or seed is None):
            with closing(open_readonly()) as db:
                defaults = metadata(db)
            end = end or date.fromisoformat(defaults["last_day"])
            if seed is None:
                seed = defaults["seed"]
        end = end or today - timedelta(days=1)
        if end >= today:
            parser.error("Use a completed UTC day for --as-of.")
        path, info = snapshot(SEED if seed is None else seed, end, create=args.command == "prepare")
        print(f"Verified synthetic data from {info['first_day']} through {end} UTC")
        print(path)
        print(path.with_suffix(".json"))
        for name, count in info["rows"].items():
            print(f"{name}: {count:,}")
        print("No model trained.")
    except ModuleNotFoundError as error:
        parser.error(f"{error}. Check the project environment and requirements-ml.txt.")
    except (GitError, sqlite3.Error, ValueError, OverflowError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
