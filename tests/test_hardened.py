"""vm --repo hardened: a local hardened repository primary on its own (local-only).

The fixture vm_hardened.json is the live response to `vm --repo hardened --tb 31.9`,
which matches the web UI's Advanced mode (Repository 33.4 TB, Working space 10.93 TB).
"""
import json
import unittest

from fake_transport import fixture, run_cli

HARDENED = {"/VmAgent": "vm_hardened.json"}
ARGS = ["vm", "--repo", "hardened", "--tb", "31.9"]
TEXT = "repo=hardened local_tb=33.4 workspace_tb=10.9\n"


class TestHardenedRequest(unittest.TestCase):
    def test_sends_block_repository_request(self):
        _, _, _, vault = run_cli(["vm", "--tb", "31.9"])
        rc, _, err, fake = run_cli(ARGS, HARDENED)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/VmAgent"])
        sent, today = fake.calls[0][1], vault.calls[0][1]
        changed = {k: v for k, v in sent.items() if today.get(k) != v}
        self.assertEqual(changed, {
            "useVDV": False, "ObjectStorage": False, "isCapTierVDCV": False,
            "immutablePerfDays": 7, "immutableCapDays": 7,
        })
        self.assertEqual((sent["Blockcloning"], sent["immutablePerf"]), (True, True))
        self.assertEqual(sent.keys(), today.keys())

    def test_immut_is_sent(self):
        _, _, _, fake = run_cli(ARGS + ["--immut", "14"], HARDENED)
        self.assertEqual(fake.calls[0][1]["immutablePerfDays"], 14)

    def test_default_repo_is_vault(self):
        _, _, _, plain = run_cli(["vm", "--tb", "31.9"])
        _, _, _, vault = run_cli(["vm", "--repo", "vault", "--tb", "31.9"])
        self.assertEqual(vault.calls, plain.calls)


class TestHardenedOutput(unittest.TestCase):
    def test_text_is_one_line_with_no_vault_keys(self):
        rc, out, err, _ = run_cli(ARGS, HARDENED)
        self.assertEqual((rc, out, err), (0, TEXT, ""))

    def test_json_is_flat_with_the_same_keys(self):
        rc, out, _, _ = run_cli(ARGS + ["--format", "json"], HARDENED)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), {"repo": "hardened", "local_tb": 33.4, "workspace_tb": 10.9})

    def test_points_add_workspace_to_the_performance_tier(self):
        rc, out, _, _ = run_cli(ARGS + ["--points"], HARDENED)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], TEXT.strip())
        self.assertEqual(lines[1], "performance(42pts,22.49TB): D1-D7x0.16* D8-D41x0.16 D42x15.95"
                                   " workspace=10.93TB")
        self.assertTrue(lines[2].startswith("(D1-D6x0.16"))
        self.assertEqual(len(lines), 3)

    def test_points_json(self):
        rc, out, _, _ = run_cli(ARGS + ["--points", "--format", "json"], HARDENED)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual(len(doc["points"]), 1)
        self.assertTrue(doc["points"][0].endswith(" workspace=10.93TB"))

    def test_dry_run_prints_the_request_unlabelled(self):
        rc, out, _, fake = run_cli(ARGS + ["--dry-run"], HARDENED)
        self.assertEqual((rc, fake.calls), (0, []))
        self.assertEqual(json.loads(out)["ObjectStorage"], False)
        self.assertEqual(len(out.splitlines()), 1)

    def test_raw_prints_the_response(self):
        rc, out, _, _ = run_cli(ARGS + ["--raw"], HARDENED)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), fixture("vm_hardened.json"))


class TestHardenedRules(unittest.TestCase):
    def rejected(self, extra):
        rc, out, err, fake = run_cli(ARGS + extra, HARDENED)
        self.assertEqual((rc, out, fake.calls), (2, "", []), extra)
        return err

    def test_immut_range_is_7_to_9999(self):
        for immut in ("6", "10000"):
            self.assertIn("--immut must be 7-9999 days on a hardened repository",
                          self.rejected(["--immut", immut, "--days", "20000"]))
        for immut in ("7", "9999"):
            rc, _, _, _ = run_cli(ARGS + ["--immut", immut, "--days", "9999"], HARDENED)
            self.assertEqual(rc, 0, immut)

    def test_days_must_cover_immut(self):
        self.assertIn("--days (14) must be >= --immut (21)", self.rejected(["--days", "14", "--immut", "21"]))

    def test_no_vault_30_day_minimums(self):
        rc, _, _, fake = run_cli(ARGS + ["--days", "7"], HARDENED)
        self.assertEqual(rc, 0)
        self.assertEqual((fake.calls[0][1]["days"], fake.calls[0][1]["immutablePerfDays"]), (7, 7))

    def test_change_floor_applies(self):
        self.assertIn("--change must be >= 0.1", self.rejected(["--change", "0.05"]))

    def test_platform_rejected_even_at_its_default_value(self):
        for platform in ("azure", "aws"):
            self.assertIn("--platform has no effect on a hardened repository",
                          self.rejected(["--platform", platform]))

    def test_archive_options_rejected_even_at_their_default_values(self):
        for flag in (["--archive"], ["--archive-days", "90"], ["--archive-immut", "180"], ["--standalone"]):
            self.assertIn("Vault Archive needs a Vault tier", self.rejected(flag), flag)

    def test_copy_not_supported_yet(self):
        rc, out, err, fake = run_cli(ARGS + ["--copy", "days=30"], HARDENED)
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertIn("error: primary: --copy with --repo hardened is not supported yet", err)

    def test_every_problem_in_one_error(self):
        err = self.rejected(["--immut", "3", "--days", "2", "--platform", "aws", "--archive",
                             "--archive-days", "120", "--change", "0"])
        self.assertEqual(err.count("error: "), 1)
        self.assertEqual(err, "error: --change must be >= 0.1: the calculator reads 0 as 1% and scales the "
                              "whole result down below 0.1%; --immut must be 7-9999 days on a hardened "
                              "repository; --days (2) must be >= --immut (3): VBR keeps locked backups past "
                              "retention, which the calculator doesn't size; --platform has no effect on a "
                              "hardened repository (block generation applies to object storage only); "
                              "--archive, --archive-days: Vault Archive needs a Vault tier in front of it, "
                              "and a hardened repository on its own has none\n")

    def test_vault_flags_still_accepted_on_vault(self):
        rc, _, _, _ = run_cli(["vm", "--repo", "vault", "--tb", "31.9", "--platform", "azure", "--archive",
                               "--years", "1"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
