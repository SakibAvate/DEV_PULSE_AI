"""Run the GitHub dashboard on loopback with optional Windows sign-in."""
import argparse
from contextlib import ExitStack
from datetime import timedelta
import getpass
from threading import Thread

from .assistant import Adapter
from .github_auth import AuthError
from .github_vault import choose_token, forget, remember
from .github_session import Session
from .github_source import GitHub
from .server import create_server
from .storage import ROOT


class Demo:
    login, uid, demo = "demo-developer", 1, True

    def discover(self):
        return {i: dict(id=i, name="sample/" + name, private=i != 1, language=lang)
                for i, (name, lang) in enumerate([("orbit-api", "Python"), ("studio", "TypeScript"),
                                                 ("mobile", "Kotlin")], 1)}

    def delivery(self, repo, now, history):
        return {kind: [dict(day=(now.date()-timedelta(days=i)).isoformat(),
                          state="failure" if i % 17 == 0 else "success")
                       for i in range(repo["id"], history+1, step)]
                for kind, step in (("runs", 2), ("deployments", 5))}

    def snapshot(self, repo, now, history=180):
        rows = []
        for day in range(history+1):
            n = day * 17 + repo["id"] * 3
            if n % 7 < 2:
                continue
            stamp = (now.date() - timedelta(days=day)).isoformat()
            for j in range(n % 6):
                rows.append(dict(day=stamp, mine=(n+j) % 3 != 0, kind="commits"))
            if n % 4 == 0:
                rows.append(dict(day=stamp, mine=True, kind="pulls", number=day+1, merged=n % 5 != 0, wait=30+n%180))
                rows.append(dict(day=stamp, mine=False, kind="reviews"))
            if n % 3 == 0:
                rows.append(dict(day=stamp, mine=True, kind="reviews"))
            if n % 5 == 0:
                rows.append(dict(day=stamp, mine=True, kind="issues", closed_hours=12+n%48))
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--qwen", action="store_true")
    parser.add_argument("--forget-token", action="store_true")
    args = parser.parse_args()
    if args.forget_token:
        return forget()
    port = 8771 if args.demo else 8770
    path = ROOT / "data" / ("github-demo.sqlite3" if args.demo else "github.sqlite3")
    with ExitStack() as stack:
        server = stack.enter_context(create_server(port=port))
        adapter = None
        if args.qwen:
            from .local_llm import runtime
            from .pilot import already_serving
            if already_serving(8769):
                raise AuthError("Stop the port 8769 pilot before starting another Qwen runtime.")
            print("Loading local Qwen for aggregate questions only…", flush=True)
            adapter = Adapter(stack.enter_context(runtime()))
        if args.demo:
            source = Demo()
        else:
            print("Use a fine-grained token with read-only Metadata, Contents, Pull requests and Issues.")
            token, can_save = choose_token()
            source = GitHub(token)
            print(f"Authenticated as @{source.login}.")
            if input("List available repository names for this account? [y/N] ").strip().lower() not in ("y", "yes"):
                return
            if can_save and input("Save or replace encrypted token for this Windows user? [y/N] ").strip().lower() == "y":
                remember(token)
            del token
        session = server.github = Session(source, path, adapter)
        stack.callback(session.stopped.set)
        Thread(target=session.schedule, daemon=True).start()
        print(f"Open http://127.0.0.1:{port}/?view=github  |  Ctrl+C ends this session.", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print("Session closed.")
    except (AuthError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("Cannot start GitHub session. Check the port, token, network and repository access.") from None
