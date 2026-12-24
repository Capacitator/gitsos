import contextlib
import io
import json
import os

from helpers import SandboxCase
from gitsos.cli import main


class JsonOutputCase(SandboxCase):
    def test_version_one_schema(self):
        repo = self.make("lock-file")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main([repo, "--json"])

        payload = json.loads(output.getvalue())
        self.assertEqual(set(payload), {
            "schema_version", "folder", "branch", "head", "upstream", "operation", "status", "findings",
        })
        self.assertIs(type(payload["schema_version"]), int)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["folder"], os.path.abspath(repo))
        self.assertEqual(set(payload["status"]), {"conflicted", "staged", "modified", "untracked"})
        finding = payload["findings"][0]
        self.assertEqual(set(finding), {"id", "severity", "title", "why", "options"})
        option = finding["options"][0]
        self.assertEqual(set(option), {"key", "label", "risk", "steps"})
        self.assertEqual(set(option["steps"][0]), {"cmd", "note"})
