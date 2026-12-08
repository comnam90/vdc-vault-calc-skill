"""`cloud` workload (VB for Azure / VB for AWS -> Vault) through the CLI entry point.

Fixtures are live /PublicCloud responses to the exact payloads the CLI sends
for CLOUD_ARGS (31.9 TiB, change 1%, 30 days, GFS 5/12/3) on each platform.
cloud_points_azure.json / cloud_points_aws.json are live /VmAgent responses for
the same inputs with the Vault flags at block generation 10 / 25 (the hybrid
--points request); their totalStorageTB equals the /PublicCloud object tier.
"""
import io
import json
import unittest
from contextlib import redirect_stderr

from fake_transport import fixture, run_cli

CLOUD_ARGS = ["cloud", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3"]
FIXTURES = {0: "cloud_azure.json", 1: "cloud_aws.json"}


def by_type(payload):
    return FIXTURES[payload["Type"]]


POINTS_FIXTURES = {10: "cloud_points_azure.json", 25: "cloud_points_aws.json"}


def by_block_gen(payload):
    return POINTS_FIXTURES[payload["blockGenerationDays"]]


RESPONSES = {"/PublicCloud": by_type, "/VmAgent": by_block_gen}


def cloud(*extra, platform="azure"):
    return run_cli(CLOUD_ARGS + ["--platform", platform] + list(extra), RESPONSES)


class TestCloudPayload(unittest.TestCase):
    def test_azure_payload_exact(self):
        rc, out, _, fake = cloud("--dry-run")
        self.assertEqual((rc, fake.calls), (0, []))
        self.assertEqual(json.loads(out), {
            "Type": 0, "VmSourceTb": 31.9, "VmChangeRatePercent": 1, "CompressionPercent": 50,
            "VmObjectRetention": {"Days": 30, "Gfs": {"Weeks": 5, "Months": 12, "Years": 3}},
            "Immutability": True, "VmImmutabilityDays": 30,
            "GrowthRatePercent": 0, "GrowthRateScopeYears": 0,
        })

    def test_aws_is_type_1(self):
        _, out, _, _ = cloud("--dry-run", platform="aws")
        self.assertEqual(json.loads(out)["Type"], 1)

    def test_flags_map_to_fields(self):
        _, out, _, _ = cloud("--change", "0.5", "--reduction", "0", "--days", "60", "--growth", "10",
                             "--forecast-years", "3", "--dry-run")
        p = json.loads(out.splitlines()[-1].split(" ", 1)[1])  # year=3
        self.assertEqual((p["VmChangeRatePercent"], p["CompressionPercent"]), (0.5, 0))
        self.assertEqual((p["VmObjectRetention"]["Days"], p["VmImmutabilityDays"]), (60, 60))
        self.assertEqual((p["GrowthRatePercent"], p["GrowthRateScopeYears"]), (10, 3))

    def test_immutability_is_retention(self):
        # VB for Azure/AWS lock backups for retention plus block generation: no separate period
        rc, out, _, _ = cloud("--days", "45", "--dry-run")
        p = json.loads(out)
        self.assertEqual((rc, p["VmObjectRetention"]["Days"], p["VmImmutabilityDays"]), (0, 45, 45))

    def test_source_unit_tb_converts_to_tib(self):
        _, out, _, _ = run_cli(["cloud", "--platform", "azure", "--tb", "35.07", "--source-unit", "tb",
                                "--dry-run"])
        self.assertEqual(json.loads(out)["VmSourceTb"], 31.896)


class TestCloudOutput(unittest.TestCase):
    def test_azure_text(self):
        rc, out, err, fake = cloud()
        self.assertEqual((rc, out, err), (0, "vault_tb=37.5 platform=azure\n", ""))
        self.assertEqual(fake.endpoints, ["/PublicCloud"])

    def test_aws_text(self):
        rc, out, _, fake = cloud(platform="aws")
        self.assertEqual((rc, out), (0, "vault_tb=39.9 platform=aws\n"))
        self.assertEqual(fake.calls[0][1]["Type"], 1)

    def test_json(self):
        rc, out, _, _ = cloud("--format", "json")
        self.assertEqual((rc, out), (0, '{"vault_tb":37.5,"platform":"azure"}\n'))

    def test_raw(self):
        rc, out, _, _ = cloud("--raw", platform="aws")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), fixture("cloud_aws.json"))

    def test_api_error_exit_3_no_stdout(self):
        rc, out, err, _ = run_cli(CLOUD_ARGS + ["--platform", "azure"],
                                  {"/PublicCloud": RuntimeError("HTTP 400: Type: bad")})
        self.assertEqual((rc, out, err), (3, "", "error: HTTP 400: Type: bad\n"))


class TestCloudRules(unittest.TestCase):
    def rejected(self, *extra):
        rc, out, err, fake = cloud(*extra)
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        return err

    def test_platform_required(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            run_cli(CLOUD_ARGS, RESPONSES)
        self.assertEqual(cm.exception.code, 2)

    def test_google_not_accepted(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            cloud(platform="google")
        self.assertEqual(cm.exception.code, 2)

    def test_immut_rejected(self):
        for n in ("14", "30", "60", "abc"):
            err = self.rejected("--immut", n)
            self.assertIn("--immut", err, n)
            self.assertIn("retention plus block generation", err, n)
            self.assertIn("--days", err, n)

    def test_days_min_30(self):
        err = self.rejected("--days", "14")
        self.assertEqual(err, "error: --days must be >= 30 for Vault\n")

    def test_archive_points_to_copy(self):
        self.assertIn('--copy "...,archive"', self.rejected("--archive"))

    def test_change_below_floor(self):
        for c in ("0", "0.05", "0.099"):
            self.assertIn("--change must be >= 0.1", self.rejected("--change", c), c)

    def test_change_at_floor_allowed(self):
        rc, _, _, _ = cloud("--change", "0.1", "--dry-run")
        self.assertEqual(rc, 0)

    def test_tb_positive(self):
        self.assertIn("--tb must be > 0", run_cli(["cloud", "--platform", "aws", "--tb", "0"])[2])


def offset_vm(delta):
    """/VmAgent answer whose totalStorageTB is moved by delta TiB from the matching fixture."""
    def answer(payload):
        body = fixture(by_block_gen(payload))
        body["data"]["totalStorageTB"] += delta
        return body
    return answer


class TestCloudPoints(unittest.TestCase):
    def test_second_request_block_gen_per_platform(self):
        for platform, bg in (("azure", 10), ("aws", 25)):
            rc, _, _, fake = cloud("--points", platform=platform)
            self.assertEqual(rc, 0)
            self.assertEqual(fake.endpoints, ["/PublicCloud", "/VmAgent"], platform)
            vm = fake.calls[1][1]
            self.assertEqual(vm["blockGenerationDays"], bg, platform)
            self.assertEqual((vm["useVDV"], vm["ObjectStorage"], vm["isCapTierVDCV"]), (True, True, True))
            self.assertEqual((vm["archiveTierEnabled"], vm["immutablePerf"]), (False, True))

    def test_second_request_same_policy(self):
        _, _, _, fake = cloud("--points", "--change", "2", "--reduction", "40", "--days", "45",
                              "--growth", "10",
                              platform="aws")
        vm = fake.calls[1][1]
        self.assertEqual((vm["sourceTB"], vm["ChangeRate"], vm["Reduction"]), (31.9, 2, 40))
        self.assertEqual((vm["days"], vm["Weeklies"], vm["Monthlies"], vm["Yearlies"]), (45, 5, 12, 3))
        # the appliance's immutability is its retention, in both requests
        self.assertEqual(fake.calls[0][1]["VmImmutabilityDays"], 45)
        self.assertEqual((vm["immutablePerfDays"], vm["immutableCapDays"]), (45, 45))
        self.assertEqual(vm["GrowthRatePercent"], 10)

    def test_points_match_vm_points_format(self):
        for platform in ("azure", "aws"):
            fx = POINTS_FIXTURES[{"azure": 10, "aws": 25}[platform]]
            _, vm_out, _, _ = run_cli(["vm", "--tb", "31.9", "--points"], {"/VmAgent": fx})
            rc, out, err, _ = cloud("--points", platform=platform)
            self.assertEqual((rc, err), (0, ""))
            lines = out.splitlines()
            self.assertEqual(lines[0], {"azure": "vault_tb=37.5 platform=azure",
                                        "aws": "vault_tb=39.9 platform=aws"}[platform])
            self.assertEqual(lines[1:], vm_out.splitlines()[1:], platform)
            self.assertGreater(len(lines), 2)

    def test_agreement_has_no_drift_key(self):
        for delta in (0, 0.04, -0.04):
            rc, out, _, _ = run_cli(CLOUD_ARGS + ["--platform", "azure", "--points"],
                                    {"/PublicCloud": by_type, "/VmAgent": offset_vm(delta)})
            self.assertEqual(rc, 0)
            self.assertEqual(out.splitlines()[0], "vault_tb=37.5 platform=azure", delta)

    def test_drift_key_when_engines_disagree(self):
        for delta, shown in ((0.06, 0.06), (-0.06, -0.06), (1.234, 1.23)):
            rc, out, _, _ = run_cli(CLOUD_ARGS + ["--platform", "aws", "--points"],
                                    {"/PublicCloud": by_type, "/VmAgent": offset_vm(delta)})
            self.assertEqual(rc, 0)
            self.assertEqual(out.splitlines()[0], f"vault_tb=39.9 platform=aws points_drift_tb={shown}")

    def test_json_points_and_drift(self):
        rc, out, _, _ = cloud("--points", "--format", "json")
        doc = json.loads(out)
        self.assertEqual((rc, doc["vault_tb"], doc["platform"]), (0, 37.5, "azure"))
        _, vm_out, _, _ = run_cli(["vm", "--tb", "31.9", "--points", "--format", "json"],
                                  {"/VmAgent": "cloud_points_azure.json"})
        self.assertEqual(doc["points"], json.loads(vm_out)["points"])
        self.assertNotIn("points_drift_tb", doc)
        _, out, _, _ = run_cli(CLOUD_ARGS + ["--platform", "azure", "--points", "--format", "json"],
                               {"/PublicCloud": by_type, "/VmAgent": offset_vm(0.5)})
        self.assertEqual(json.loads(out)["points_drift_tb"], 0.5)

    def test_dry_run_shows_both_requests(self):
        rc, out, _, fake = cloud("--points", "--dry-run", platform="aws")
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["Type"], 1)
        self.assertEqual(json.loads(lines[1])["blockGenerationDays"], 25)

    def test_raw_shows_both_responses(self):
        rc, out, _, _ = cloud("--points", "--raw")
        self.assertEqual(rc, 0)
        self.assertEqual([json.loads(line) for line in out.splitlines()],
                         [fixture("cloud_azure.json"), fixture("cloud_points_azure.json")])

    def test_points_request_error_exit_3_no_stdout(self):
        rc, out, err, _ = run_cli(CLOUD_ARGS + ["--platform", "azure", "--points"],
                                  {"/PublicCloud": by_type, "/VmAgent": RuntimeError("HTTP 500: boom")})
        self.assertEqual((rc, out, err), (3, "", "error: HTTP 500: boom\n"))


if __name__ == "__main__":
    unittest.main()
