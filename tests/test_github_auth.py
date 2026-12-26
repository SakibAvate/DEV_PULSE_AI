import io
import json
import sys
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from devpulse import github_auth as auth


class GitHubAuthTests(unittest.TestCase):
    def setUp(self):
        self.token = "github_pat_" + "fixture_" * 6
        self.connect = self.enterContext(patch.object(auth.http.client, "HTTPSConnection"))
        self.conn = self.connect.return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.read.return_value = json.dumps({
            "login": "sample-user", "id": 42, "email": "hidden@example.invalid"
        }).encode()
        self.enterContext(patch.object(sys, "argv", ["github_auth"]))
        self.stdin = self.enterContext(patch.object(sys, "stdin"))
        self.stdin.isatty.return_value = True
        self.prompt = self.enterContext(patch.object(auth.getpass, "getpass", return_value=self.token))
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.enterContext(redirect_stderr(self.out))

    def test_one_identity_request_only(self):
        self.assertEqual(auth.main(), 0)
        self.connect.assert_called_once_with("api.github.com", timeout=12)
        self.conn.request.assert_called_once()
        call = self.conn.request.call_args
        self.assertEqual(call.args, ("GET", "/user"))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + self.token)
        self.conn.close.assert_called_once()
        self.assertIn("@sample-user", self.out.getvalue())
        self.assertNotIn("hidden@example", self.out.getvalue())
        self.assertNotIn(self.token, self.out.getvalue())

    def test_refuse_classic_password_or_header_injection(self):
        for value in ["", "password", "ghp_" + "x" * 40, self.token + "\r\nX: y"]:
            self.assertRaises(auth.AuthError, auth.verify_identity, value)
        self.connect.assert_not_called()

    def test_no_redirect_or_error_body(self):
        for code in [301, 307, 401, 403, 429, 500]:
            self.response.status = code
            self.assertEqual(auth.main(), 1)
        self.assertEqual(self.conn.request.call_count, 6)
        self.response.read.assert_not_called()

    def test_invalid_response_and_transport_failure_are_private(self):
        for body in [b"[]", b"x" * 65537, b'{"id":true,"login":"name"}',
                     json.dumps({"id": 1, "login": self.token}).encode()]:
            self.response.read.return_value = body
            self.assertEqual(auth.main(), 1)
        self.conn.request.side_effect = TimeoutError(self.token)
        self.assertEqual(auth.main(), 1)
        self.assertNotIn(self.token, self.out.getvalue())

    def test_no_echo_fallback(self):
        def fallback(prompt):
            warnings.warn("unsafe", auth.getpass.GetPassWarning)
            return self.token
        self.prompt.side_effect = fallback
        self.assertEqual(auth.main(), 2)
        self.connect.assert_not_called()

    def test_refuse_pipes_and_arguments(self):
        self.stdin.isatty.return_value = False
        self.assertEqual(auth.main(), 2)
        self.stdin.isatty.return_value = True
        sys.argv.append(self.token)
        self.assertEqual(auth.main(), 2)
        self.prompt.assert_not_called()
        self.connect.assert_not_called()
