"""Serve DevPulse reports on the IPv4 loopback interface."""

import argparse
import csv
import io
import json
import socket
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .analytics import report
from .seed import initialize
from .storage import DEFAULT_DB, metadata, open_readonly

REPORTS = {"/api/overview": "overview", "/api/reviews": "reviews", "/api/deployments": "deployments"}
WEB = Path(__file__).parent / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/charts.js": ("charts.js", "text/javascript; charset=utf-8"),
    "/pulse.svg": ("pulse.svg", "image/svg+xml"),
}


def csv_report(payload):
    fields = list(payload["series"][0])
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["repo", "synthetic", *fields])
    for row in payload["series"]:
        writer.writerow([payload["repo"], True, *(row[key] for key in fields)])
    return stream.getvalue().encode("utf-8")


def parse_filters(query):
    filters = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
    if set(filters) - {"days", "repo"} or any(len(items) != 1 for items in filters.values()):
        raise ValueError("Use one days and one repo filter at most.")
    days = filters.get("days", ["30"])[0]
    if not days.isascii() or not days.isdecimal() or len(days) > 2:
        raise ValueError("Invalid number of days.")
    return int(days), filters.get("repo", ["all"])[0]


class LocalServer(ThreadingHTTPServer):
    # Windows permits a second server on a port when SO_REUSEADDR is set.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class RequestHandler(BaseHTTPRequestHandler):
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

    def do_GET(self):
        try:
            url = urlsplit(self.path)
            if url.path in ASSETS:
                filename, mime = ASSETS[url.path]
                self.respond(200, (WEB / filename).read_bytes(), mime)
                return
            export = url.path == "/api/overview.csv"
            if not export and url.path not in REPORTS:
                self.json(404, {"error": "Not found."})
                return
            days, repo = parse_filters(url.query)
            with closing(open_readonly(self.server.db_path)) as db:
                payload = report(db, "overview" if export else REPORTS[url.path], days, repo)
            if export:
                filename = f"devpulse-{payload['end']}-{days}d.csv"
                self.respond(200, csv_report(payload), "text/csv; charset=utf-8", filename)
            else:
                self.json(200, payload)
        except ValueError as error:
            self.json(400, {"error": str(error)})
        except sqlite3.Error:
            self.json(500, {"error": "Unable to read the sample database."})
        except ConnectionError:
            # A filter change can cancel the previous request.
            return
        except OSError:
            self.json(500, {"error": "Unable to load dashboard files."})


def create_server(path=DEFAULT_DB, port=8765):
    if not path.exists():
        initialize(path)
    with closing(open_readonly(path)) as db:
        metadata(db)
    server = LocalServer(("127.0.0.1", port), RequestHandler)
    server.db_path = path
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        with create_server(args.db, args.port) as server:
            print(f"DevPulse listening at http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, OverflowError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
