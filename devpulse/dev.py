"""Local VS Code development commands. No extension or package installs required."""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from .storage import ROOT


def source_version():
    package = ROOT / "devpulse"
    files = [*package.rglob("*.py"), *(package / "web").glob("*")]
    return sorted((str(path.relative_to(package)), path.stat().st_mtime_ns) for path in files if path.is_file())


def serve(port, repo):
    from .server import create_server

    with create_server(port=port, repo=repo, watch=True) as server:
        def stop_on_eof():
            # The supervisor closes its pipe on a save, Ctrl+C or task termination.
            os.read(sys.stdin.fileno(), 1)
            server.shutdown()

        threading.Thread(target=stop_on_eof, daemon=True).start()
        print(f"DevPulse listening at http://127.0.0.1:{server.server_port}/?view=git", flush=True)
        print(f"ML dashboard http://127.0.0.1:{server.server_port}/?view=ml", flush=True)
        server.serve_forever(poll_interval=.1)


def watch(port, repo):
    previous = None
    child = None

    def stop():
        if child:
            child.stdin.close()
            child.wait(timeout=5)

    try:
        while True:
            current = source_version()
            if current != previous:
                if previous is not None:
                    print("Source changed. Restarting DevPulse.", flush=True)
                stop()
                previous = current
                child = subprocess.Popen([sys.executable, "-u", "-m", "devpulse.dev", "serve",
                                          "--port", str(port), "--repo", str(repo)],
                                         cwd=ROOT, stdin=subprocess.PIPE)
            elif child and child.poll() is not None:
                stop()
                print("Server stopped. Save a source file to retry or press Ctrl+C to exit.", flush=True)
                child = None
            time.sleep(.6)
    finally:
        stop()


def monitor(port, once=False):
    while True:
        conn = HTTPConnection("127.0.0.1", port, timeout=35)
        try:
            conn.request("GET", "/api/git?days=30")
            response = conn.getresponse()
            data = json.loads(response.read())
            if response.status != 200:
                print(data.get("error", "Report unavailable"), flush=True)
            else:
                counts = data["current"]
                tip = data["recent"][0]["oid"][:9] if data["recent"] else "no recent commits"
                print(f"{data['synced']}  {data['repo']} / {data['branch']}  {tip}  "
                      f"30d: {counts['commits']} commits  +{counts['additions']} "
                      f"-{counts['deletions']}  {counts['contributors']} contributors", flush=True)
        except (OSError, HTTPException, ValueError, KeyError) as error:
            print(f"DevPulse unavailable on port {port}: {error}", flush=True)
        finally:
            conn.close()
        if once:
            return
        time.sleep(10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["watch", "monitor", "serve"])
    parser.add_argument("--port", type=int)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--once", action="store_true", help="Print a single monitor update")
    args = parser.parse_args()
    try:
        if args.command == "watch":
            watch(args.port or 8767, args.repo.resolve())
        elif args.command == "serve":
            serve(args.port, args.repo)
        else:
            monitor(args.port or 8765, args.once)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
