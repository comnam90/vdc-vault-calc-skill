"""`cloud` workload (VB for Azure / VB for AWS -> Vault) through the CLI entry point.

Fixtures are live /PublicCloud responses to the exact payloads the CLI sends
for CLOUD_ARGS (31.9 TiB, change 1%, 30 days, GFS 5/12/3) on each platform.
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


RESPONSES = {"/PublicCloud": by_type}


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
        p = json.loads(out)
        self.assertEqual((p["VmChangeRatePercent"], p["CompressionPercent"]), (0.5, 0))
        self.assertEqual((p["VmObjectRetention"]["Days"], p["VmImmutabilityDays"]), (60, 60))
        self.assertEqual((p["GrowthRatePercent"], p["GrowthRateScopeYears"]), (10, 3))

    def test_immut_may_exceed_days(self):
        rc, out, _, _ = cloud("--immut", "90", "--dry-run")
        p = json.loads(out)
        self.assertEqual((rc, p["VmObjectRetention"]["Days"], p["VmImmutabilityDays"]), (0, 30, 90))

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

    def test_immut_min_30(self):
        self.assertIn("--immut must be >= 30", self.rejected("--immut", "14"))

    def test_days_min_30(self):
        # --immut defaults to --days, so both minimums are reported
        err = self.rejected("--days", "14")
        self.assertIn("--days must be >= 30", err)

    def test_archive_points_to_copy(self):
        self.assertIn('--copy "...,archive"', self.rejected("--archive"))

    def test_change_below_floor(self):
        for c in ("0", "0.05", "0.099"):
            self.assertIn("--change must be >= 0.1", self.rejected("--change", c), c)

    def test_change_at_floor_allowed(self):
        rc, _, _, _ = cloud("--change", "0.1", "--dry-run")
        self.assertEqual(rc, 0)

    def test_points_not_supported_yet(self):
        self.assertIn("--points is not supported for cloud", self.rejected("--points"))

    def test_tb_positive(self):
        self.assertIn("--tb must be > 0", run_cli(["cloud", "--platform", "aws", "--tb", "0"])[2])


if __name__ == "__main__":
    unittest.main()
