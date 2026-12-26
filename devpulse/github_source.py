"""Read selected GitHub repositories. Discard prose, code and contributor identities."""
from datetime import UTC, datetime, timedelta
import re
from urllib.parse import urlencode

from .github_auth import AuthError, EmptyHistory, github_get, identity


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError
    return dt.astimezone(UTC)


class GitHub:
    demo = False

    def __init__(self, token):
        self.login, self.uid = identity(token)
        self._token = token

    def get(self, path):
        return github_get(self._token, path, limit=12_000_000)

    def pages(self, path, **query):
        # Build every page locally. Never follow URLs supplied in a response.
        for page in range(1, 101):
            rows = self.get(path + "?" + urlencode(dict(query, per_page=100, page=page)))
            if not isinstance(rows, list) or len(rows) > 100:
                raise ValueError
            yield from rows
            if len(rows) < 100:
                return
        raise AuthError("Pagination limit reached. No partial report was saved.")

    def discover(self):
        repos = {}
        for r in self.pages("/user/repos", sort="full_name", direction="asc"):
            key, name = r["id"], r["full_name"]
            if (type(key) is not int or key < 1 or type(r["private"]) is not bool or
                    not re.fullmatch(r"[\w-]+/[\w.-]+", name, re.ASCII) or name.split("/")[1] in (".", "..")):
                raise ValueError
            repos[key] = dict(id=key, name=name, private=r["private"], language=r["language"])
        return repos

    def snapshot(self, repo, now):
        base = "/repos/" + repo["name"]
        meta = self.get(base)
        if meta["id"] != repo["id"] or meta["private"] != repo["private"]:
            raise AuthError("Repository identity or visibility changed. Reconnect to GitHub.")
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=180)
        events = {}

        def add(kind, key, dt, actor, **values):
            if start <= dt <= now:
                events[kind, key] = dict(kind=kind, day=dt.date().isoformat(),
                                         mine=(actor or {}).get("id") == self.uid, **values)

        try:
            for row in self.pages(base + "/commits", since=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  until=now.strftime("%Y-%m-%dT%H:%M:%SZ")):
                add("commits", row["sha"], timestamp(row["commit"]["committer"]["date"]), row["author"])
        except EmptyHistory:
            if meta.get("size") != 0 or events:
                raise AuthError("GitHub reported a commit history conflict.") from None

        for resource in ("pulls", "issues"):
            for row in self.pages(base + "/" + resource, state="all", sort="created", direction="desc"):
                created = timestamp(row["created_at"])
                if created < start:
                    break
                if created > now:
                    continue
                if resource == "issues":
                    if "pull_request" not in row:
                        closed = timestamp(row["closed_at"]) if row["closed_at"] else None
                        hours = (closed - created).total_seconds()/3600 if closed and closed <= now else None
                        add("issues", row["id"], created, row["user"], closed_hours=hours)
                    continue
                number = row["number"]
                if type(number) is not int or number <= 0:
                    raise ValueError
                waits = []
                for review in self.pages(f"{base}/pulls/{number}/reviews"):
                    if not review.get("submitted_at") or review["state"] == "PENDING":
                        continue
                    submitted = timestamp(review["submitted_at"])
                    if not created <= submitted <= now:
                        continue
                    add("reviews", review["id"], submitted, review["user"])
                    if review["user"] and row["user"] and review["user"]["id"] != row["user"]["id"]:
                        waits.append((submitted - created).total_seconds()/60)
                merged = bool(row["merged_at"] and timestamp(row["merged_at"]) <= now)
                add("pulls", row["id"], created, row["user"], merged=merged,
                    wait=min(waits, default=None))
        return list(events.values())
