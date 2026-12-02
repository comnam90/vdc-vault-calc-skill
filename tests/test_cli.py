"""CLI behaviour through the entry point with a fake transport.

Expected text/JSON lines are the calculator web page results for the reference
cases (VM 23.8 / 28.9; NAS 50 TiB defaults). Golden files under
fixtures/golden/ were captured from the CLI before the target-pipeline
refactor and pin dry-run, points and payload bytes.
"""
import json
import unittest

from fake_transport import fixture, golden, run_cli

VM_ARGS = ["vm", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3", "--archive"]
NAS_ARGS = ["nas", "--tb", "50"]
VM_TEXT = "vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33\n"
NAS_TEXT = "vault_tb=60.8 vault_tb_m1=54.0 gfs_tb=0.0 puts_mo=910/2504\n"


def compact(obj):
    return json.dumps(obj, separators=(",", ":")) + "\n"


class TestVmCli(unittest.TestCase):
    def test_change_below_floor_exits_2_no_request(self):
        # /VmAgent reads 0 as 1% and scales the whole result down below 0.1%
        for c in ("0", "0.05", "0.099"):
            rc, out, err, fake = run_cli(["vm", "--tb", "10", "--change", c])
            self.assertEqual((rc, out, fake.calls), (2, "", []), c)
            self.assertIn("--change must be >= 0.1", err, c)

    def test_change_at_floor_allowed(self):
        rc, _, _, fake = run_cli(["vm", "--tb", "10", "--change", "0.1"])
        self.assertEqual(rc, 0)
        self.assertEqual(fake.calls[0][1]["ChangeRate"], 0.1)

    def test_nas_change_has_no_floor(self):
        rc, _, _, _ = run_cli(["nas", "--tb", "10", "--change", "0"])
        self.assertEqual(rc, 0)

    def test_text(self):
        rc, out, err, fake = run_cli(VM_ARGS)
        self.assertEqual((rc, out, err), (0, VM_TEXT, ""))
        self.assertEqual(fake.endpoints, ["/VmAgent"])
        self.assertEqual(compact(fake.calls[0][1]), golden("vm_archive_dry_run.json"))

    def test_json(self):
        rc, out, _, _ = run_cli(VM_ARGS + ["--format", "json"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, '{"vault_tb":23.8,"archive_tb":28.9,"immut_overhead_tb":1.6,'
                              '"puts_k_mo_perf":[12711,3122],"puts_k_mo_arch":[2.5,3.33]}\n')

    def test_points_text(self):
        rc, out, _, _ = run_cli(VM_ARGS + ["--points"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, golden("vm_archive_points.txt"))
        self.assertTrue(out.startswith(VM_TEXT))

    def test_points_json(self):
        rc, out, _, _ = run_cli(VM_ARGS + ["--points", "--format", "json"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, golden("vm_archive_points.json"))

    def test_raw(self):
        rc, out, _, fake = run_cli(VM_ARGS + ["--raw"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, compact(fixture("vm_vault_archive.json")))
        self.assertEqual(fake.endpoints, ["/VmAgent"])

    def test_dry_run_sends_nothing(self):
        rc, out, _, fake = run_cli(VM_ARGS + ["--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, golden("vm_archive_dry_run.json"))
        self.assertEqual(fake.calls, [])

    def test_block_generation_by_platform(self):
        for platform, days in (("azure", 10), ("aws", 30)):
            _, _, _, fake = run_cli(["vm", "--tb", "10", "--platform", platform])
            self.assertEqual(fake.calls[0][1]["blockGenerationDays"], days, platform)

    def test_base_url_passed_to_transport(self):
        _, _, _, fake = run_cli(VM_ARGS + ["--base-url", "http://example.invalid/api"])
        self.assertEqual(fake.base_urls, ["http://example.invalid/api"])

    def test_validation_exit_2_no_request(self):
        rc, out, err, fake = run_cli(["vm", "--tb", "10", "--archive", "--months", "3"])
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertIn("weeks>=26", err)

    def test_api_error_exit_3_no_stdout(self):
        rc, out, err, fake = run_cli(VM_ARGS, {"/VmAgent": RuntimeError("HTTP 500: boom")})
        self.assertEqual((rc, out), (3, ""))
        self.assertEqual(err, "error: HTTP 500: boom\n")
        self.assertEqual(fake.endpoints, ["/VmAgent"])


class TestNasCli(unittest.TestCase):
    def test_text(self):
        rc, out, err, fake = run_cli(NAS_ARGS)
        self.assertEqual((rc, out, err), (0, NAS_TEXT, ""))
        self.assertEqual(fake.endpoints, ["/Unstructured"])
        self.assertEqual(compact(fake.calls[0][1]), golden("nas_default_dry_run.json"))

    def test_json(self):
        rc, out, _, _ = run_cli(NAS_ARGS + ["--format", "json"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, '{"vault_tb":60.8,"vault_tb_m1":54.0,"gfs_tb":0.0,"puts_mo":[910,2504]}\n')

    def test_raw(self):
        rc, out, _, _ = run_cli(NAS_ARGS + ["--raw"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, compact(fixture("nas_vault.json")))

    def test_dry_run_sends_nothing(self):
        rc, out, _, fake = run_cli(NAS_ARGS + ["--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, golden("nas_default_dry_run.json"))
        self.assertEqual(fake.calls, [])

    def test_block_generation_by_platform(self):
        for platform, days in (("azure", 10), ("aws", 30)):
            _, _, _, fake = run_cli(NAS_ARGS + ["--platform", platform])
            self.assertEqual(fake.calls[0][1]["blockGenerationDays"], days, platform)

    def test_points_rejected_exit_2(self):
        rc, _, err, fake = run_cli(NAS_ARGS + ["--points"])
        self.assertEqual((rc, fake.calls), (2, []))
        self.assertIn("--points is only supported for vm", err)

    def test_api_error_exit_3_no_stdout(self):
        rc, out, err, _ = run_cli(NAS_ARGS, {"/Unstructured": RuntimeError("network: down")})
        self.assertEqual((rc, out, err), (3, "", "error: network: down\n"))


if __name__ == "__main__":
    unittest.main()
