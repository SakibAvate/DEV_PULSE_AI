"""One-shot GitHub identity check. No repository requests or stored credentials."""

import getpass
import http.client
import json
import re
import sys
import warnings
from contextlib import closing


class AuthError(Exception):
    """Only fixed, safe messages are displayed in the terminal."""


def verify_identity(token: str) -> str:
    if not re.fullmatch(r"github_pat_[A-Za-z0-9_]{20,255}", token):
        raise AuthError("Use a fine-grained GitHub token. Check the copied value.")
    try:
        # A fixed TLS destination and no redirects keep the bearer header on GitHub.
        with closing(http.client.HTTPSConnection("api.github.com", timeout=12)) as conn:
            conn.set_debuglevel(0)
            conn.request("GET", "/user", headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "DevPulse-Identity-Check",
            })
            with conn.getresponse() as response:
                if response.status == 401:
                    raise AuthError("GitHub rejected the token. Check for expiration or revocation.")
                if response.status in (403, 429):
                    raise AuthError("GitHub restricted this request. Check policies or retry later.")
                if response.status != 200:
                    raise AuthError("Unexpected GitHub response. No redirects followed.")
                raw = response.read(65537)
                if len(raw) > 65536:
                    raise ValueError
                user = json.loads(raw)
                login = user.get("login") if isinstance(user, dict) else None
                if (not isinstance(login, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", login)
                        or login.startswith("github_pat_") or type(user.get("id")) is not int
                        or user["id"] <= 0):
                    raise ValueError
                return login
    except (OSError, http.client.HTTPException):
        raise AuthError("Secure connection failed. Check network and TLS settings.") from None
    except (ValueError, RecursionError):
        raise AuthError("Invalid GitHub identity response.") from None


def main() -> int:
    if len(sys.argv) != 1 or not sys.stdin.isatty():
        print("Use the interactive VS Code task without arguments or piped input.", file=sys.stderr)
        return 2
    print("This check sends one GET /user request to api.github.com. No token is saved.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            login = verify_identity(getpass.getpass("Fine-grained GitHub token (hidden): "))
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning, OSError):
        print("Cancelled or hidden input unavailable.", file=sys.stderr)
        return 2
    except AuthError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"GitHub identity verified: @{login}")
    print("Confirm this is your account. Repository access and token permissions were not checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
