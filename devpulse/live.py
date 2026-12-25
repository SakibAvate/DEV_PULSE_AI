"""Read committed activity from a server-selected local Git working tree."""

import os
import sqlite3
import subprocess
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .analytics import WINDOWS
from .insights import RULES, RuleError, analyse, read_rules

LIMIT = 10000


class GitError(Exception):
    """Safe diagnostic to display when the selected repository cannot be read."""


def git(root, *args, optional=False):
    # No remote transport, interactive prompts, pagers, text converters or hooks.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    try:
        run = subprocess.run(
            ["git", "--no-pager", "-c", "core.hooksPath=NUL" if os.name == "nt" else "core.hooksPath=/dev/null",
             "-c", "core.fsmonitor=false", "-c", "log.showSignature=false", *args],
            cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError("Git exceeded the 30 second read timeout.") from exc
    except OSError as exc:
        raise GitError("Check the Git installation and the configured repository path.") from exc
    if run.returncode and not (optional and run.returncode == 1):
        raise GitError("Cannot read this repository. Check the local path and Git permissions.")
    return run.stdout.decode("utf-8", "replace")


def references(root):
    if not (root / ".git").exists():
        raise GitError("Choose a local Git working tree root with --repo.")
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD", optional=True).strip()
    refs = git(root, "for-each-ref", "--format=%(refname:strip=2) %(objectname) %(committerdate:unix)",
               "refs/heads/")
    tips, dates = {}, {}
    for line in refs.splitlines():
        name, oid, timestamp = line.split(" ")
        tips[name] = oid
        dates[name] = datetime.fromtimestamp(int(timestamp), UTC).date()
    if not branch:
        branch = "HEAD (detached)"
        tips[branch] = git(root, "rev-parse", "--verify", "HEAD").strip()
        stamp = git(root, "show", "-s", "--format=%ct", tips[branch]).strip()
        dates[branch] = datetime.fromtimestamp(int(stamp), UTC).date()
    return branch, tips, dates


def collect(db, root, tips, first_day):
    db.executescript("""
        CREATE TABLE events (oid TEXT PRIMARY KEY, stamp TEXT, author TEXT, subject TEXT,
                             additions INTEGER, deletions INTEGER, files INTEGER);
        CREATE TABLE changes (oid TEXT, path TEXT, additions INTEGER, deletions INTEGER);
        CREATE INDEX file_commits ON changes(oid);
    """)
    if not tips:
        return {}
    # Pin the traversal to the exact tips we observed. A ref change is picked up next poll.
    raw = git(root, "log", "-z", "--no-color", "--no-show-signature", "--no-notes",
              "--no-ext-diff", "--no-textconv", "--no-renames", "--numstat", "--root",
              "--diff-merges=off", "--encoding=UTF-8", "--format=%x00%H%x00%P%x00%ct%x00%an%x00%s",
              f"--max-count={LIMIT + 1}", f"--since-as-filter={first_day}T00:00:00Z",
              *sorted(set(tips.values())), "--")
    # NUL-delimited records preserve tabs, spaces, and newlines in file names.
    parts = iter(raw.split("\0"))
    parents = {}
    for field in parts:
        if not field:
            continue
        oid = field
        if len(parents) == LIMIT:
            raise GitError(f"More than {LIMIT:,} commits in the comparison period. Choose a smaller repository.")
        parents[oid] = next(parts).split()
        stamp = datetime.fromtimestamp(int(next(parts)), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        author, subject = next(parts), next(parts)
        added = removed = count = 0
        for change in parts:
            if not change:
                break
            a, d, path = change.lstrip("\n").split("\t", 2)
            a, d = (0, 0) if a == "-" else (int(a), int(d))
            db.execute("INSERT INTO changes VALUES (?, ?, ?, ?)", (oid, path, a, d))
            added += a
            removed += d
            count += 1
        db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (oid, stamp, author, subject[:240], added, removed, count))
    return parents


def branch_rows(tips, parents, events):
    rows = []
    for name, oid in tips.items():
        pending, seen = [oid], set()
        while pending:
            item = pending.pop()
            if item in seen or item not in parents:
                continue
            seen.add(item)
            pending.extend(parents[item])
        active = seen.intersection(events)
        rows.append({"name": name, "commits": len(active), "tip": oid[:9],
                     "latest": max((events[h] for h in active), default=None)})
    return sorted(rows, key=lambda r: r["commits"], reverse=True)


def summarize(db, root, branch, tips, parents, today, days):
    start = today - timedelta(days=days - 1)
    prior = start - timedelta(days=days)
    stop = (today + timedelta(days=1)).isoformat()
    window = (start.isoformat(), stop)

    def query(sql, args=window):
        return [dict(r) for r in db.execute(sql, args)]

    counts = """count(*) commits, coalesce(sum(additions),0) additions,
                coalesce(sum(deletions),0) deletions, count(distinct author) contributors"""
    totals = f"SELECT {counts} FROM events WHERE stamp >= ? AND stamp < ?"
    dates = query(f"""SELECT substr(stamp,1,10) date, {counts} FROM events
                      WHERE stamp >= ? AND stamp < ? GROUP BY date""")
    by_day = {r["date"]: r for r in dates}
    series = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        series.append(by_day.get(day, dict(date=day, commits=0, additions=0, deletions=0, contributors=0)))
    authors = query(f"""SELECT author, {counts} FROM events WHERE stamp >= ? AND stamp < ?
                        GROUP BY author ORDER BY commits DESC, author LIMIT 20""")
    hotspots = query("""SELECT path, count(*) commits, sum(c.additions) additions, sum(c.deletions) deletions
                        FROM changes c JOIN events USING(oid) WHERE stamp >= ? AND stamp < ?
                        GROUP BY path ORDER BY commits DESC, sum(c.additions + c.deletions) DESC, path LIMIT 20""")
    recent = query("""SELECT * FROM events WHERE stamp >= ? AND stamp < ?
                      ORDER BY stamp DESC, rowid LIMIT 25""")
    events = dict(db.execute("SELECT oid,stamp FROM events WHERE stamp >= ? AND stamp < ?", window))
    return dict(synthetic=False, repo=root.name, branch=branch, start=window[0], end=today.isoformat(),
                days=days, current=query(totals)[0], previous=query(totals, (prior.isoformat(), window[0]))[0],
                series=series, authors=authors, hotspots=hotspots, recent=recent,
                branches=branch_rows(tips, parents, events))


class LiveGit:
    """One in-memory snapshot per server. Refresh on ref changes or UTC rollover."""

    def __init__(self, root: Path, history=None, rules_path=RULES):
        self.root = root.resolve()
        self.lock = threading.Lock()
        self.revision = None
        self.reports = {}
        self.generation = 0
        self.history = history
        self.rules_path = rules_path
        self.rules = None
        self.analysis = None
        self.active = set()
        self.files = {}
        self.synced = None

    def snapshot(self, days):
        """Return the last dashboard scan without invoking Git or evaluating rules."""
        with self.lock:
            if not self.revision or self.revision[0] != datetime.now(UTC).date():
                raise LookupError("Refresh Live Git to load a current UTC snapshot.")
            return self.reports[days], dict(self.revision[2]), self.synced

    def _evaluate(self, today):
        rules = read_rules(self.rules_path)
        if self.analysis is None or self.rules != rules:
            analysis, findings = analyse(self.events, today, rules, self.first_seen)
            if self.history:
                self.history.record(findings)
            self.analysis = analysis
            self.rules = rules
            self.active = {f["key"] for f in findings}

    def file_history(self, path, days):
        if days not in WINDOWS:
            raise ValueError("Invalid file history period.")
        with self.lock:
            if path not in self.files:
                raise LookupError("File unavailable. Refresh the Git report.")
            start = self.reports[days]["start"]
            return [r for r in self.files[path] if r["stamp"] >= start]

    def report(self, days, *, insights=False):
        if days not in WINDOWS:
            raise ValueError("Choose a period of 7, 14, 30, or 90 days.")
        with self.lock:
            branch, tips, dates = references(self.root)
            today = datetime.now(UTC).date()
            key = today, branch, tips
            if self.revision != key:
                with closing(sqlite3.connect(":memory:")) as db:
                    db.row_factory = sqlite3.Row
                    first = today - timedelta(days=max(WINDOWS) * 2 - 1)
                    parents = collect(db, self.root, tips, first)
                    reports = {n: summarize(db, self.root, branch, tips, parents, today, n)
                               for n in WINDOWS}
                    events = [dict(e) for e in db.execute(
                        "SELECT * FROM events WHERE stamp < ? ORDER BY stamp DESC, rowid",
                        ((today + timedelta(days=1)).isoformat(),))]
                    # Keep drill-downs for exactly the paths shown across supported ranges.
                    files = {h["path"]: [] for r in reports.values() for h in r["hotspots"]}
                    for item in db.execute("""
                            SELECT path, oid, stamp, author, subject, c.additions, c.deletions
                            FROM changes c JOIN events USING(oid) ORDER BY stamp DESC"""):
                        if item["path"] in files and item["stamp"][:10] <= today.isoformat():
                            files[item["path"]].append(dict(item))
                self.files = files
                self.events = events
                # An ancestor outside the scan window establishes earlier history.
                older = any(parent not in parents for group in parents.values() for parent in group)
                self.first_seen = first if older else min(dates.values(), default=today)
                for summary in reports.values():
                    for row in summary["branches"]:
                        row["tip_date"] = dates[row["name"]].isoformat()
                        row["age"] = max(0, (today - dates[row["name"]]).days)
                self.reports = reports
                self.analysis = None
                self.revision = key
                self.generation += 1
            self.synced = datetime.now(UTC).isoformat(timespec="seconds")
            result = {**self.reports[days], "generation": self.generation, "synced": self.synced}
            try:
                self._evaluate(today)
            except (RuleError, OSError, sqlite3.Error) as error:
                if insights:
                    raise
                result["insights_error"] = str(error) if isinstance(error, RuleError) else "Alert history unavailable."
            else:
                if insights:
                    result["insights"] = self.analysis
                    result["alerts"] = self.history.list(self.active) if self.history else []
            return result
