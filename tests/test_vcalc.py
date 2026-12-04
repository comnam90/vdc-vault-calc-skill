"""VM and NAS payloads, Vault rules, summaries and units, through the CLI entry point."""
import json
import unittest

from fake_transport import run_cli, vcalc

VM_ARGS = ["vm", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3", "--archive"]


def sent(argv):
    """The payload the CLI sends for argv (exit 0 expected)."""
    rc, _, err, fake = run_cli(argv)
    assert rc == 0, err
    return fake.calls[0][1]


class TestVmPayload(unittest.TestCase):
    def test_matches_web_ui_request(self):
        p = sent(VM_ARGS)
        # Fields taken from the web UI's Vault VM/Agent request
        expected = {
            "sourceTB": 31.9, "ChangeRate": 1, "Reduction": 50, "backupWindowHours": 8,
            "blockGenerationDays": 10, "useVDV": True, "days": 30,
            "Weeklies": 5, "Monthlies": 12, "Yearlies": 3, "Blockcloning": True,
            "ObjectStorage": True, "immutablePerf": True, "immutablePerfDays": 30,
            "archiveTierEnabled": True, "archiveTierStandalone": False, "archiveTierDays": 90,
            "isCapTierVDCV": True, "copyCapacityTierEnabled": False, "moveCapacityTierEnabled": False,
        }
        for k, v in expected.items():
            self.assertEqual(p[k], v, k)

    def test_aws_block_generation(self):
        self.assertEqual(sent(["vm", "--tb", "10", "--platform", "aws"])["blockGenerationDays"], 30)

    def test_archive_immut_sent(self):
        self.assertEqual(sent(VM_ARGS + ["--archive-immut", "365"])["immutableCapDays"], 365)
        self.assertEqual(sent(VM_ARGS)["immutableCapDays"], 180)


class TestVmValidation(unittest.TestCase):
    def check(self, extra, msg, cmd=("vm", "--tb", "10")):
        rc, out, err, fake = run_cli([*cmd, *extra])
        self.assertEqual((rc, out, fake.calls), (2, "", []), extra)
        self.assertIn(msg, err)

    def accepted(self, argv):
        rc, _, err, _ = run_cli(argv)
        self.assertEqual((rc, err), (0, ""), argv)

    def test_archive_needs_gfs(self):
        self.check(["--archive", "--months", "3"], "weeks>=26")

    def test_archive_days_min(self):
        self.check(["--archive", "--years", "1", "--archive-days", "60"], "archive-days")

    def test_days_min(self):
        self.check(["--days", "14"], "days must be >= 30")

    def test_days_vs_immut(self):
        self.check(["--days", "40", "--immut", "60"], "must be >= --immut")

    def test_vault_min_immut(self):
        self.check(["--immut", "14"], "Vault minimum")

    def test_archive_min_immut(self):
        self.check(["--archive", "--years", "1", "--archive-immut", "90"], "Vault Archive minimum")

    def test_archive_on_aws_rejected(self):
        self.check(["--platform", "aws"], "Vault Archive needs an Azure-edition Vault performance tier",
                   cmd=VM_ARGS)

    def test_nas_min_immut(self):
        self.check(["--immut", "7"], "Vault minimum", cmd=("nas", "--tb", "10"))

    def test_nas_immut_may_exceed_days(self):
        # Unstructured immutability starts when retention marks versions for deletion,
        # so the lock adds to retention instead of needing to fit inside it.
        pc = sent(["nas", "--tb", "50", "--days", "30", "--immut", "180"])["primaryCopy"]
        self.assertEqual((pc["retentionDays"], pc["repo"]["immutabilityDays"]), (30, 180))

    def test_nas_has_no_retention_minimum(self):
        # Vault's 30-day minimum is on immutability only; NAS retention may be shorter.
        self.accepted(["nas", "--tb", "10", "--days", "7", "--immut", "30"])

    def test_nas_days_must_be_positive(self):
        for days in ("0", "-5"):
            self.check(["--days", days], "--days must be >= 1", cmd=("nas", "--tb", "10"))

    def test_vm_days_must_cover_immut(self):
        self.check(["--days", "30", "--immut", "180"], "--days (30) must be >= --immut (180)")

    def test_long_immut_allowed(self):
        self.accepted(["vm", "--tb", "10", "--days", "400", "--immut", "365"])

    def test_valid(self):
        self.accepted(VM_ARGS)

    def test_archive_on_azure_still_valid(self):
        self.accepted(VM_ARGS + ["--platform", "azure"])


class TestVmSummary(unittest.TestCase):
    def test_text_output_is_small(self):
        rc, out, _, _ = run_cli(VM_ARGS)
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6"))
        self.assertNotIn("capacity_tb", out)
        self.assertLess(len(out), 150)

    def test_points_compaction(self):
        rc, out, _, _ = run_cli(VM_ARGS + ["--points"])
        self.assertEqual(rc, 0)
        _, perf, arch, _ = out.splitlines()
        self.assertTrue(perf.startswith("performance(36pts"))
        self.assertIn("D1-D6x0.16*", perf)
        self.assertIn("M12/Y1x2.87*", arch)
        self.assertIn("Y3x15.95*", arch)


class TestNas(unittest.TestCase):
    def test_payload(self):
        p = sent(["nas", "--tb", "50", "--type", "object", "--months", "12"])
        self.assertEqual(p["sourceData"]["sourceType"], 1)
        self.assertEqual(p["sourceData"]["itemsCountM"], 50)
        self.assertEqual(p["sourceData"]["dailyChangeRatePct"], 0.5)
        self.assertEqual(p["sourceData"]["dataReductionPct"], 10)
        self.assertEqual(p["primaryCopy"]["repo"], {"repoMedia": 1, "immutability": True, "immutabilityDays": 30})
        self.assertEqual(p["primaryCopy"]["retentionMonths"], 12)
        self.assertEqual(p["blockGenerationDays"], 10)

    def test_summary(self):
        rc, out, _, _ = run_cli(["nas", "--tb", "50", "--format", "json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), {"vault_tb": 60.8, "vault_tb_m1": 54.0, "gfs_tb": 0.0,
                                           "puts_mo": [910, 2504]})


class TestUnits(unittest.TestCase):
    def test_decimal_tb_converted_to_tib(self):
        self.assertEqual(sent(["vm", "--tb", "10", "--source-unit", "tb"])["sourceTB"], 9.0949)

    def test_tib_default_passthrough(self):
        self.assertEqual(sent(["nas", "--tb", "10"])["sourceData"]["sourceDataTB"], 10)


class TestErrors(unittest.TestCase):
    # The fake transport replaces post(), so the HTTP error body parser is tested directly.
    def test_flatten_validation_problem(self):
        raw = json.dumps({"errors": {"ArchiveTierDays": ["must be >= 90"]}}).encode()
        self.assertEqual(vcalc._flatten_err(raw), "ArchiveTierDays: must be >= 90")


if __name__ == "__main__":
    unittest.main()
