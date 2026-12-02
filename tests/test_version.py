"""The CLI's User-Agent carries the plugin version."""
import json
import os
import unittest
from unittest import mock

from fake_transport import vcalc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestVersion(unittest.TestCase):
    def test_version_matches_plugin_manifest(self):
        with open(os.path.join(ROOT, "plugin", ".claude-plugin", "plugin.json")) as f:
            self.assertEqual(vcalc.VERSION, json.load(f)["version"])

    def test_user_agent_carries_version(self):
        seen = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"success": true}'

        def fake_urlopen(req, timeout=None):
            seen.append(req.get_header("User-agent"))
            return Resp()

        with mock.patch.object(vcalc.urllib.request, "urlopen", fake_urlopen):
            vcalc.post("/VmAgent", {}, "http://example.invalid")
        self.assertEqual(seen, [f"vcalc/{vcalc.VERSION}"])


if __name__ == "__main__":
    unittest.main()
