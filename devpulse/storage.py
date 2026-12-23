"""SQLite storage for the local, read-only analytics sample."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "devpulse.sqlite3"
VERSION = 1

SCHEMA = """
CREATE TABLE dataset (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    version INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    first_day TEXT NOT NULL,
    last_day TEXT NOT NULL CHECK (last_day >= first_day)
);
CREATE TABLE repositories (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    language TEXT NOT NULL
);
CREATE TABLE contributors (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL
);
CREATE TABLE pull_requests (
    id INTEGER PRIMARY KEY,
    repo_id INTEGER NOT NULL REFERENCES repositories,
    author_id INTEGER NOT NULL REFERENCES contributors,
    title TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('merged', 'open', 'closed')),
    ended_at TEXT,
    CHECK ((state = 'open') = (ended_at IS NULL)),
    CHECK (ended_at > opened_at)
);
CREATE TABLE commits (
    id INTEGER PRIMARY KEY,
    repo_id INTEGER NOT NULL REFERENCES repositories,
    author_id INTEGER NOT NULL REFERENCES contributors,
    committed_at TEXT NOT NULL,
    additions INTEGER NOT NULL CHECK (additions >= 0),
    deletions INTEGER NOT NULL CHECK (deletions >= 0)
);
CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    pr_id INTEGER NOT NULL REFERENCES pull_requests,
    reviewer_id INTEGER NOT NULL REFERENCES contributors,
    reviewed_at TEXT NOT NULL
);
CREATE TABLE deployments (
    id INTEGER PRIMARY KEY,
    pr_id INTEGER NOT NULL REFERENCES pull_requests,
    deployed_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('success', 'failed'))
);
CREATE INDEX commit_time ON commits(committed_at, repo_id);
CREATE INDEX pr_open_time ON pull_requests(opened_at, repo_id);
CREATE INDEX pr_end_time ON pull_requests(ended_at, repo_id);
CREATE INDEX review_time ON reviews(pr_id, reviewed_at);
CREATE INDEX deployment_time ON deployments(deployed_at);
"""


def open_readonly(path: Path = DEFAULT_DB) -> sqlite3.Connection:
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def metadata(db: sqlite3.Connection) -> dict:
    row = db.execute("SELECT * FROM dataset WHERE id = 1").fetchone()
    if not row or row["version"] != VERSION:
        raise ValueError("This DevPulse dataset version is unsupported.")
    return dict(row)


def existing_dataset(path: Path, seed: int, as_of: date | None) -> dict:
    try:
        with closing(open_readonly(path)) as db:
            info = metadata(db)
    except (sqlite3.Error, ValueError) as error:
        raise ValueError(f"Cannot recognize {path}. Existing file left unchanged.") from error
    if info["seed"] != seed or (as_of and info["last_day"] != as_of.isoformat()):
        raise ValueError("Different dataset already exists. Choose another --db path.")
    return info
