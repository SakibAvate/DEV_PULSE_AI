"""No inference. Exercise the local runtime boundary using canned HTTP responses."""

import hashlib
import json
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from devpulse import local_llm, pilot, retrieval
from devpulse.assistant import Adapter, Rejected
from devpulse.storage import ROOT


def response(content, finish="stop", **extra):
    message = dict(content=content, role="assistant", **extra)
    return 200, json.dumps(dict(choices=[dict(message=message, finish_reason=finish)])).encode()


class LocalBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.provider = local_llm.LocalQwen(1, "example")
        self.provider._call = Mock()
        self.route = dict(stage="route", question="How did shipping go?", source="sample",
                          options=[dict(topic="deployments"), dict(topic=None)])

    def test_schema_and_response_resolution(self):
        self.provider._call.return_value = response('{"choice":"deployments"}')
        output = self.provider.complete(self.route, timeout=1.25)
        self.assertEqual(json.loads(output), {"topic": "deployments"})
        path, limit, data = self.provider._call.call_args.args
        self.assertEqual((limit, path), (1.25, "/v1/chat/completions"))
        self.assertFalse(data["stream"])
        self.assertNotIn("tools", data)
        schema = data["response_format"]["json_schema"]["schema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["choice"]["enum"], ["deployments", "clarify"])

    def test_no_generated_numbers_or_citations(self):
        plan = dict(operation="compare_commits", refs=["E1", "E2", "E3"], direction="down")
        query = dict(stage="answer", question="Compare commits", source="sample", topic="activity",
                     start="2026-12-16", end="2026-12-22", facts=[], options=[plan])
        self.provider._call.return_value = response('{"choice":"compare_commits"}')
        self.assertEqual(json.loads(self.provider.complete(query, timeout=5)), plan)
        for raw in ('{"choice":"compare_commits","refs":["X"]}', '{"choice":"clarify"}',
                    '{"choice":"compare_commits","value":17}', '{"choice":"compare_commits","choice":"bad"}'):
            self.provider._call.return_value = response(raw)
            with self.assertRaises(Rejected):
                self.provider.complete(query, timeout=5)

    def test_untrusted_response_and_redirects(self):
        for invalid in ((302, b""), (500, b""), response('{"choice":"coverage"}'),
                        response('{"choice":"deployments"}', finish="length"),
                        response('{"choice":"deployments"}', tool_calls=["outside"])):
            self.provider._call.return_value = invalid
            with self.assertRaises(Rejected):
                self.provider.complete(self.route, timeout=5)

    def test_live_blocked_before_model_request(self):
        adapter = Adapter(self.provider, sources=("sample", "ml"))
        with self.assertRaises(ValueError):
            adapter.ask(None, dict(question="Compare commits", filters={"source": "live"}))
        self.provider._call.assert_not_called()

    def test_benchmark_data_is_synthetic_without_git_calls(self):
        server = pilot.fixture(None)
        self.assertEqual(sum(map(len, pilot.CASES.values())), 30)
        with patch("devpulse.live.git", side_effect=AssertionError("Live Git must not run")):
            for topic in retrieval.TOPICS["live"]:
                query = dict(source="live", topic=topic)
                if topic == "alert":
                    query["id"] = "1"
                packet = retrieval.retrieve(server, query)
                self.assertEqual(packet["scope"]["repo"], "fictional-workspace")

    def test_corrupt_artifact_prevents_startup(self):
        with TemporaryDirectory(dir=ROOT) as folder, patch("subprocess.Popen") as start:
            path = Path(folder) / "test.gguf"
            path.write_bytes(b"test bytes")
            with self.assertRaises(RuntimeError):
                local_llm.verified_file(path, "0" * 64)
            with self.assertRaises(RuntimeError):
                local_llm.prepare(path.parent)
            start.assert_not_called()

    def test_runtime_extraction_is_scoped_and_checked_on_reuse(self):
        with TemporaryDirectory(dir=ROOT) as folder:
            root = Path(folder)
            archive = root / "test.zip"
            with zipfile.ZipFile(archive, "w") as out:
                out.writestr("test/llama-server.exe", b"placeholder only")
                out.writestr("test/ignored.exe", b"ignore")
                out.writestr("test/ggml.dll", b"placeholder")
            sums = {archive.name: hashlib.sha256(archive.read_bytes()).hexdigest()}
            with patch.object(local_llm, "ARCHIVES", sums), patch.object(local_llm, "CHECKSUMS", sums):
                exe = local_llm.prepare(root)
                self.assertEqual(exe, root / local_llm.TAG / "llama-server.exe")
                self.assertFalse((exe.parent / "ignored.exe").exists())
                self.assertEqual(local_llm.prepare(root), exe)
                exe.write_bytes(b"changed")
                with self.assertRaises(RuntimeError):
                    local_llm.prepare(root)
