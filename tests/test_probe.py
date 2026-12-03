"""tools/probe.py --save: write a live response body as a fixture (send is faked)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import probe  # noqa: E402

from fake_transport import fixture  # noqa: E402

VM = ["vm", "--tb", "31.9"]


def run(argv, status=200, body=None):
    """Run probe.main(argv) with send faked. Returns (exit code, stdout, stderr, sent payloads)."""
    body = fixture("vm_vault_30d.json") if body is None else body
    sent = []

    def send(path, payload, base=None):
        sent.append(payload)
        return status, body

    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(probe, "send", send), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = probe.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 2
            err.write(str(e.code) if not isinstance(e.code, int) else "")
    return rc, out.getvalue(), err.getvalue(), sent


class TestSave(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "x.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_save_writes_the_body_in_the_fixtures_format(self):
        body = fixture("vm_sobr_move.json")
        rc, out, _, sent = run(["--save", self.path, "--pick", "totalStorageTB", "--"] + VM, body=body)
        self.assertEqual((rc, len(sent)), (0, 1))
        self.assertIn("status=200 totalStorageTB=", out)
        with open(self.path) as f:
            text = f.read()
        self.assertEqual(json.loads(text), body)
        with open(os.path.join(HERE, "fixtures", "vm_sobr_move.json")) as f:
            self.assertEqual(text, f.read())

    def test_save_writes_nothing_on_an_error_status(self):
        rc, _, err, _ = run(["--save", self.path, "--"] + VM, status=400, body={"messages": ["bad"]})
        self.assertNotEqual(rc, 0)
        self.assertIn("not saved", err)
        self.assertFalse(os.path.exists(self.path))

    def test_save_needs_exactly_one_request(self):
        rc, _, err, sent = run(["--save", self.path, "--"] + VM + ["--copy", "days=60"])
        self.assertNotEqual(rc, 0)
        self.assertIn("one request", err)
        self.assertEqual(sent, [])
        self.assertFalse(os.path.exists(self.path))

    def test_save_with_dry_run_is_refused(self):
        rc, _, err, sent = run(["--save", self.path, "--dry-run", "--"] + VM)
        self.assertNotEqual(rc, 0)
        self.assertEqual(sent, [])



SPLIT = ["vm", "--repo", "hardened", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3",
         "--capacity", "move", "--immut", "30", "--archive"]


class TestTier(unittest.TestCase):
    """A split SOBR sends one request per tier; --tier picks one, so --save can capture it."""
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "x.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_tier_saves_one_request_of_a_split(self):
        for tier, window, archive in (("performance", 30, False), ("capacity", 14, True)):
            rc, out, _, sent = run(["--save", self.path, "--tier", tier, "--"] + SPLIT)
            self.assertEqual((rc, len(sent)), (0, 1), tier)
            self.assertEqual((sent[0]["capacityTierDays"], sent[0]["archiveTierEnabled"]), (window, archive))
            self.assertTrue(out.startswith(f"target=primary tier={tier} path=/VmAgent status=200"), out)
            self.assertTrue(os.path.exists(self.path))

    def test_dry_run_labels_each_tier(self):
        rc, out, _, sent = run(["--dry-run", "--"] + SPLIT)
        self.assertEqual((rc, sent), (0, []))
        self.assertEqual([l.split(" {", 1)[0] for l in out.splitlines()],
                         ["target=primary tier=capacity path=/VmAgent",
                          "target=primary tier=performance path=/VmAgent"])

    def test_an_unknown_tier_is_refused(self):
        rc, _, err, sent = run(["--tier", "archive", "--"] + SPLIT)
        self.assertNotEqual(rc, 0)
        self.assertIn("no request with tier archive (tiers: capacity, performance)", err)
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
