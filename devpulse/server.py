"""Serve DevPulse reports on the IPv4 loopback interface."""

import argparse
import csv
import io
import json
import socket
import sqlite3
import time
from datetime import UTC, datetime
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlsplit

from .analytics import report
from .assistant import Adapter, Simulated
from .evidence import EvidenceError, SnapshotChanged
from .history import AlertHistory
from .insights import RULES, RuleError
from .live import GitError, LiveGit
from .retrieval import retrieve
from .seed import initialize
from .storage import DEFAULT_DB, ROOT, metadata, open_readonly

REPORTS = {"/api/overview": "overview", "/api/reviews": "reviews", "/api/deployments": "deployments"}
WEB = Path(__file__).parent / "web"
ASSETS = {
    "/github.js": ("github.js", "text/javascript; charset=utf-8"),
    "/github_views.js": ("github_views.js", "text/javascript; charset=utf-8"),
    "/briefing.js": ("briefing.js", "text/javascript; charset=utf-8"),
    "/github.css": ("github.css", "text/css; charset=utf-8"),
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/chat.js": ("chat.js", "text/javascript; charset=utf-8"),
    "/chat.css": ("chat.css", "text/css; charset=utf-8"),
    "/charts.js": ("charts.js", "text/javascript; charset=utf-8"),
    "/live.js": ("live.js", "text/javascript; charset=utf-8"),
    "/live.css": ("live.css", "text/css; charset=utf-8"),
    "/insights.js": ("insights.js", "text/javascript; charset=utf-8"),
    "/insights.css": ("insights.css", "text/css; charset=utf-8"),
    "/ml.js": ("ml.js", "text/javascript; charset=utf-8"),
    "/ml.css": ("ml.css", "text/css; charset=utf-8"),
    "/pulse.svg": ("pulse.svg", "image/svg+xml"),
}


def csv_report(payload):
    fields = list(payload["series"][0])
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["repo", "synthetic", *fields])
    name = payload["repo"]
    if name.lstrip().startswith(("=", "+", "-", "@")):
        name = "'" + name
    for row in payload["series"]:
        writer.writerow([name, payload["synthetic"], *(row[key] for key in fields)])
    return stream.getvalue().encode("utf-8")


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate filter.")
    return result


def parse_filters(query, *, detail=False):
    filters = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
    previous = detail and filters.get("period") == ["previous"]
    if previous:
        del filters["period"]
    if set(filters) - {"days", "repo"} or any(len(items) != 1 for items in filters.values()):
        raise ValueError("Use one days and one repo filter at most.")
    days = filters.get("days", ["30"])[0]
    if not days.isascii() or not days.isdecimal() or len(days) > 2:
        raise ValueError("Invalid number of days.")
    return int(days), filters.get("repo", ["all"])[0], previous


class LocalServer(ThreadingHTTPServer):
    # Windows permits a second server on a port when SO_REUSEADDR is set.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class RequestHandler(BaseHTTPRequestHandler):
    def local_request(self):
        host = self.headers.get("Host")
        return host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}") and (
            self.headers.get("Origin") in (None, "http://" + host))

    def live_report(self, url):
        if "repo" in parse_qs(url.query, keep_blank_values=True):
            raise ValueError("Select the local working tree with --repo at startup.")
        days, _, _ = parse_filters(url.query)
        payload = self.server.live.report(days, insights=url.path == "/api/insights")
        if url.path.endswith(".csv"):
            self.respond(200, csv_report(payload), "text/csv; charset=utf-8",
                         f"devpulse-git-{payload['end']}-{days}d.csv")
        else:
            self.json(200, payload)

    def respond(self, status, data, mime, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, status, data):
        self.respond(status, json.dumps(data, separators=(",", ":")).encode(), "application/json")

    def do_HEAD(self):
        self.do_GET()

    def evidence(self, query=None, body=b"", *, ask=False):
        try:
            if query is None:
                limit = 4096 if ask else 1024
                if self.headers.get_content_type() != "application/json" or not 1 <= len(body) <= limit:
                    raise ValueError("Expected a small JSON request.")
                filters = json.loads(body, object_pairs_hook=unique_fields)
                if ask:
                    if self.path == "/api/chat":
                        self.json(200, self.server.assistant.chat(self.server, filters))
                    else:
                        self.json(200, self.server.assistant.ask(self.server, filters))
                    return
            else:
                filters = unique_fields(parse_qsl(query, keep_blank_values=True,
                                                  strict_parsing=True, max_num_fields=8))
                if "terms" in filters:
                    raise ValueError("Send search terms in a JSON POST body.")
            self.json(200, retrieve(self.server, filters))
        except SnapshotChanged as error:
            self.json(409, {"error": str(error)})
        except EvidenceError as error:
            self.json(503, {"error": str(error)})
        except LookupError as error:
            self.json(404, {"error": str(error)})
        except (ValueError, RecursionError) as error:
            self.json(400, {"error": str(error) if type(error) is ValueError else "Invalid JSON."})

    def do_POST(self):
        if self.path not in ("/api/evidence", "/api/ask", "/api/chat", "/api/alerts", "/api/github"):
            self.send_error(501)
            return
        # Windows can reset a socket closed with unread request bytes. Consume a
        # bounded body before replying, but never parse it before checking origin.
        try:
            length = int(self.headers.get("Content-Length", "0"))
            self.connection.settimeout(5)
            body = self.rfile.read(length) if 0 < length <= 4096 else b""
            if len(body) != length:
                raise ValueError("Invalid request size.")
        except (ValueError, TimeoutError):
            self.json(400, {"error": "Invalid request body."})
            return
        if self.path == "/api/github":
            if (not self.local_request() or self.headers.get("X-DevPulse") != "github"
                    or self.headers.get_content_type() != "application/json"):
                self.json(403, {"error": "Use the local GitHub dashboard."})
                return
            session = getattr(self.server, "github", None)
            if session is None:
                self.json(200, {"disconnected": True})
                return
            try:
                data = json.loads(body, object_pairs_hook=unique_fields)
                self.json(200, session.request(data))
            except (ValueError, RecursionError, OverflowError):
                self.json(400, {"error": "Check the selection or reload for the latest snapshot."})
            except (sqlite3.Error, OSError):
                self.json(503, {"error": "Local report unavailable. Retry the sync."})
            return
        if self.path in ("/api/evidence", "/api/ask", "/api/chat"):
            if not self.local_request():
                self.json(403, {"error": "Use the local dashboard address."})
                return
            self.evidence(body=body, ask=self.path != "/api/evidence")
            return
        if not self.local_request() or self.headers.get("X-DevPulse") != "review":
            self.json(403, {"error": "Review alerts from the local dashboard."})
            return
        try:
            if self.headers.get_content_type() != "application/json" or not 1 <= len(body) <= 512:
                raise ValueError("Expected a small JSON review request.")
            data = json.loads(body)
            if not isinstance(data, dict) or set(data) != {"id", "state"} or type(data["id"]) is not int:
                raise ValueError("Provide an alert id and state.")
            self.server.live.history.review(data["id"], data["state"])
            self.json(200, data)
        except LookupError as error:
            self.json(404, {"error": str(error)})
        except (ValueError, OverflowError):
            self.json(400, {"error": "Invalid alert review."})
        except (sqlite3.Error, OSError):
            self.json(503, {"error": "Could not save the review. Try again."})

    def do_GET(self):
        try:
            if not self.local_request():
                self.json(403, {"error": "Use the local dashboard address."})
                return
            url = urlsplit(self.path)
            if url.path == "/api/chat/status":
                self.json(200, self.server.assistant.status())
                return
            if url.path == "/api/evidence":
                self.evidence(url.query)
                return
            if url.path == "/api/ml":
                from .ml.dashboard import report as model_report
                filters = parse_qs(url.query, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
                if set(filters) - {"repo"}:
                    raise ValueError("Only a synthetic repository can be selected.")
                self.json(*model_report(filters.get("repo", ["core-api"])[0]))
                return
            if url.path == "/api/ml/coverage":
                from .ml.__main__ import git_coverage
                if url.query:
                    raise ValueError("Choose the local Git source when starting DevPulse.")
                coverage = git_coverage(datetime.now(UTC).date(), self.server.live.root)
                self.server.last_coverage = dict(coverage, synced=datetime.now(UTC).isoformat())
                self.json(200, coverage)
                return
            if url.path in ("/api/git", "/api/git.csv", "/api/insights"):
                self.live_report(url)
                return
            if url.path == "/api/alerts":
                query = parse_qs(url.query, strict_parsing=True, max_num_fields=1)
                if set(query) != {"id"}:
                    raise ValueError("Expected an alert id.")
                self.json(200, self.server.live.history.evidence(int(query["id"][0])))
                return
            if url.path == "/api/file":
                query = parse_qs(url.query, strict_parsing=True, max_num_fields=2)
                if set(query) != {"path", "days"}:
                    raise ValueError("Expected a file and time period.")
                self.json(200, self.server.live.file_history(query["path"][0], int(query["days"][0])))
                return
            if url.path == "/api/version":
                self.json(200, {"watch": self.server.watch, "version": self.server.version})
                return
            if url.path in ASSETS:
                filename, mime = ASSETS[url.path]
                self.respond(200, (WEB / filename).read_bytes(), mime)
                return
            export = url.path == "/api/overview.csv"
            if not export and url.path not in REPORTS:
                self.json(404, {"error": "Not found."})
                return
            days, repo, previous = parse_filters(url.query, detail=url.path in ("/api/reviews", "/api/deployments"))
            with closing(open_readonly(self.server.db_path)) as db:
                payload = report(db, "overview" if export else REPORTS[url.path], days, repo,
                                 previous_period=previous)
            if export:
                filename = f"devpulse-{payload['end']}-{days}d.csv"
                self.respond(200, csv_report(payload), "text/csv; charset=utf-8", filename)
            else:
                self.json(200, payload)
        except (GitError, RuleError) as error:
            self.json(503, {"error": str(error)})
        except LookupError as error:
            self.json(404, {"error": str(error)})
        except (ValueError, OverflowError) as error:
            self.json(400, {"error": str(error)})
        except sqlite3.Error:
            self.json(500, {"error": "Unable to read the local database."})
        except ConnectionError:
            # A filter change can cancel the previous request.
            return
        except OSError:
            self.json(500, {"error": "Unable to load dashboard files."})


def create_server(path=DEFAULT_DB, port=8765, repo=ROOT, watch=False, *,
                  history_path=ROOT / "data" / "alerts.sqlite3", rules_path=RULES):
    if path.resolve() == history_path.resolve():
        raise ValueError("Select separate files for sample data and alert history.")
    if not path.exists():
        initialize(path)
    with closing(open_readonly(path)) as db:
        metadata(db)
    server = LocalServer(("127.0.0.1", port), RequestHandler)
    server.db_path = path
    server.live = LiveGit(repo, AlertHistory(repo, history_path), rules_path)
    server.last_coverage = None
    server.assistant = Adapter(Simulated())
    server.watch = watch
    server.version = str(time.time_ns())
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--repo", type=Path, default=ROOT, help="Local Git working tree root")
    parser.add_argument("--watch", action="store_true", help="Enable browser reload for the development runner")
    args = parser.parse_args()
    try:
        with create_server(args.db, args.port, args.repo, args.watch) as server:
            print(f"DevPulse listening at http://127.0.0.1:{server.server_port}", flush=True)
            print(f"Local Git source: {server.live.root}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, OverflowError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
