import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "plugin", "skills", "vdc-vault-calc", "scripts"))
import vcalc  # noqa: E402


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name)) as f:
        return json.load(f)


VM_ARGS = ["vm", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3", "--archive"]


class TestVmPayload(unittest.TestCase):
    def test_matches_web_ui_request(self):
        a = vcalc.parser().parse_args(VM_ARGS)
        p = vcalc.build_vm(a)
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
        a = vcalc.parser().parse_args(VM_ARGS + ["--platform", "aws"])
        self.assertEqual(vcalc.build_vm(a)["blockGenerationDays"], 30)


class TestVmValidation(unittest.TestCase):
    def check(self, extra, msg):
        a = vcalc.parser().parse_args(["vm", "--tb", "10"] + extra)
        with self.assertRaisesRegex(vcalc.UsageError, msg):
            vcalc.validate_vm(a)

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

    def test_long_immut_allowed(self):
        a = vcalc.parser().parse_args(["vm", "--tb", "10", "--days", "400", "--immut", "365"])
        vcalc.validate_vm(a)

    def test_archive_immut_sent(self):
        a = vcalc.parser().parse_args(VM_ARGS + ["--archive-immut", "365"])
        self.assertEqual(vcalc.build_vm(a)["immutableCapDays"], 365)
        a = vcalc.parser().parse_args(VM_ARGS)
        self.assertEqual(vcalc.build_vm(a)["immutableCapDays"], 180)

    def test_nas_min_immut(self):
        a = vcalc.parser().parse_args(["nas", "--tb", "10", "--immut", "7"])
        with self.assertRaisesRegex(vcalc.UsageError, "Vault minimum"):
            vcalc.validate_nas(a)

    def test_valid(self):
        a = vcalc.parser().parse_args(VM_ARGS)
        vcalc.validate_vm(a)

    def test_cli_exit_2_no_network(self):
        with mock.patch.object(vcalc, "post") as post, mock.patch("sys.stderr"):
            rc = vcalc.main(["vm", "--tb", "10", "--archive", "--months", "3"])
        self.assertEqual(rc, 2)
        post.assert_not_called()

    def test_archive_on_aws_exits_2_no_network(self):
        err = []
        with mock.patch.object(vcalc, "post") as post, \
                mock.patch("sys.stderr") as stderr:
            stderr.write.side_effect = err.append
            rc = vcalc.main(VM_ARGS + ["--platform", "aws"])
        self.assertEqual(rc, 2)
        post.assert_not_called()
        self.assertIn("Vault Archive needs an Azure-edition Vault performance tier", "".join(err))

    def test_archive_on_azure_still_valid(self):
        a = vcalc.parser().parse_args(VM_ARGS + ["--platform", "azure"])
        vcalc.validate_vm(a)


class TestVmSummary(unittest.TestCase):
    def test_matches_web_ui_result(self):
        s = vcalc.summarise_vm(fixture("vm_vault_archive.json")["data"])
        self.assertEqual(s["vault_tb"], 23.8)
        self.assertEqual(s["archive_tb"], 28.9)
        self.assertEqual(s["immut_overhead_tb"], 1.6)
        self.assertNotIn("capacity_tb", s)

    def test_text_output_is_small(self):
        data = fixture("vm_vault_archive.json")["data"]
        line = vcalc.fmt_text(vcalc.summarise_vm(data))
        self.assertTrue(line.startswith("vault_tb=23.8 archive_tb=28.9"))
        self.assertLess(len(line), 150)

    def test_points_compaction(self):
        lines = vcalc.compact_points(fixture("vm_vault_archive.json")["data"]["restorePoints"])
        self.assertTrue(lines[0].startswith("performance(36pts"))
        self.assertIn("D1-D6x0.16*", lines[0])
        self.assertIn("M12/Y1x2.87*", lines[1])
        self.assertIn("Y3x15.95*", lines[1])


class TestNas(unittest.TestCase):
    def test_payload(self):
        a = vcalc.parser().parse_args(["nas", "--tb", "50", "--type", "object", "--months", "12"])
        p = vcalc.build_nas(a)
        self.assertEqual(p["sourceData"]["sourceType"], 1)
        self.assertEqual(p["sourceData"]["itemsCountM"], 50)
        self.assertEqual(p["sourceData"]["dailyChangeRatePct"], 0.5)
        self.assertEqual(p["sourceData"]["dataReductionPct"], 10)
        self.assertEqual(p["primaryCopy"]["repo"], {"repoMedia": 1, "immutability": True, "immutabilityDays": 30})
        self.assertEqual(p["primaryCopy"]["retentionMonths"], 12)
        self.assertEqual(p["blockGenerationDays"], 10)

    def test_summary(self):
        s = vcalc.summarise_nas(fixture("nas_vault.json")["data"])
        self.assertEqual(s, {"vault_tb": 60.8, "vault_tb_m1": 54.0, "gfs_tb": 0.0, "puts_mo": [910, 2504]})


class TestUnits(unittest.TestCase):
    def test_decimal_tb_converted_to_tib(self):
        out = []
        with mock.patch("builtins.print", side_effect=lambda x, **k: out.append(x)):
            vcalc.main(["vm", "--tb", "10", "--source-unit", "tb", "--dry-run"])
        self.assertEqual(json.loads(out[0])["sourceTB"], 9.0949)

    def test_tib_default_passthrough(self):
        out = []
        with mock.patch("builtins.print", side_effect=lambda x, **k: out.append(x)):
            vcalc.main(["nas", "--tb", "10", "--dry-run"])
        self.assertEqual(json.loads(out[0])["sourceData"]["sourceDataTB"], 10)


class TestErrors(unittest.TestCase):
    def test_flatten_validation_problem(self):
        raw = json.dumps({"errors": {"ArchiveTierDays": ["must be >= 90"]}}).encode()
        self.assertEqual(vcalc._flatten_err(raw), "ArchiveTierDays: must be >= 90")


if __name__ == "__main__":
    unittest.main()
