import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devpulse import dev
from devpulse.storage import ROOT


class DevTests(unittest.TestCase):
    def test_watch_restarts_and_closes_children(self):
        processes = []
        popen = subprocess.Popen

        def launch(*args, **kwargs):
            proc = popen(*args, **kwargs, stdout=subprocess.PIPE)
            processes.append(proc)
            self.addCleanup(proc.stdout.close)
            return proc

        def changes():
            yield "original"
            for version in ("python save", "web save", "finished"):
                child = processes[-1]
                line = child.stdout.readline()
                self.assertIn(b"DevPulse listening at http://127.0.0.1:", line)
                if version == "finished":
                    raise KeyboardInterrupt
                yield version

        with patch.object(dev.subprocess, "Popen", side_effect=launch), \
             patch.object(dev, "source_version", side_effect=changes()), \
             patch.object(dev.time, "sleep"), redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                dev.watch(0, ROOT)
        self.assertEqual([p.returncode for p in processes], [0, 0, 0])

    def test_source_version_and_monitor(self):
        with TemporaryDirectory(dir=ROOT) as tmp, patch.object(dev, "ROOT", Path(tmp)):
            package = Path(tmp) / "devpulse"
            (package / "web").mkdir(parents=True)
            first = dev.source_version()
            (package / "code.py").touch()
            second = dev.source_version()
            (package / "web" / "test.css").touch()
            self.assertNotEqual(first, second)
            self.assertNotEqual(second, dev.source_version())
        with patch.object(dev, "HTTPConnection") as conn, redirect_stdout(io.StringIO()) as output:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({
                "recent": [], "repo": "sample", "branch": "main", "synced": "now",
                "current": {"commits": 0, "additions": 0, "deletions": 0, "contributors": 0}
            })
            dev.monitor(8765, once=True)
            self.assertIn("sample / main", output.getvalue())
            conn.return_value.close.assert_called_once()
