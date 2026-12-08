"""Backup copy jobs (`--copy`) on cloud, through the CLI entry point with a fake transport.

A cloud copy is a VBR backup copy job reading the appliance's vault, so it is
sized with the VM request at VBR block generation (Azure 10, AWS 30), not the
appliance's 10/25, and checked with the vm rules.

Fixtures are live responses: cloud_azure.json is `cloud --platform azure --tb 31.9
--weeks 5 --months 12 --years 3` (37.5); vm_vault_archive.json is `vm --tb 31.9
--weeks 5 --months 12 --years 3 --archive` (23.8 / 28.9), the exact request the
copy below sends. COPY_ARGS is the cloud copy case in the weekly live job.
"""
import json
import unittest

from fake_transport import fixture, run_cli

CLOUD = {0: "cloud_azure.json", 1: "cloud_aws.json"}
VM_BY_BLOCK_GEN = {10: "cloud_points_azure.json", 25: "cloud_points_aws.json", 30: "vm_vault_30d.json"}


def public_cloud(payload):
    return CLOUD[payload["Type"]]


def vm_agent(payload):
    if payload["archiveTierEnabled"]:
        return "vm_vault_archive.json"
    return VM_BY_BLOCK_GEN[payload["blockGenerationDays"]]


RESPONSES = {"/PublicCloud": public_cloud, "/VmAgent": vm_agent}
GFS = ["--weeks", "5", "--months", "12", "--years", "3"]
COPY_ARGS = ["cloud", "--platform", "azure", "--tb", "31.9"] + GFS + [
    "--copy", "weeks=5,months=12,years=3,archive"]
PRIMARY_LINE = "target=primary platform=azure vault_tb=37.5"
COPY1_LINE = ("target=copy1 platform=azure vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 "
              "puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33")


def cloud_run(*specs, platform="azure", extra=(), responses=RESPONSES):
    argv = ["cloud", "--platform", platform, "--tb", "31.9"] + list(extra)
    for s in specs:
        argv += ["--copy", s]
    return run_cli(argv, responses)


class TestCloudCopyOutput(unittest.TestCase):
    def test_text_one_line_per_target_then_total(self):
        rc, out, err, fake = run_cli(COPY_ARGS, RESPONSES)
        self.assertEqual((rc, err), (0, ""))
        # 37.4825 + 23.7655 = 61.248 -> 61.2 (summing the rounded parts would give 61.3)
        self.assertEqual(out, f"{PRIMARY_LINE}\n{COPY1_LINE}\ntotal vault_tb=61.2 archive_tb=28.9\n")
        self.assertEqual(fake.endpoints, ["/PublicCloud", "/VmAgent"])

    def test_json(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual(doc["targets"][0], {"target": "primary", "platform": "azure", "vault_tb": 37.5})
        self.assertEqual(doc["targets"][1]["archive_tb"], 28.9)
        self.assertEqual(doc["total"], {"vault_tb": 61.2, "archive_tb": 28.9})

    def test_dry_run_labels_each_request(self):
        rc, out, _, fake = run_cli(COPY_ARGS + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("target=primary path=/PublicCloud {"))
        self.assertTrue(lines[1].startswith("target=copy1 path=/VmAgent {"))

    def test_raw_labels_each_response(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines(), [
            "target=primary path=/PublicCloud " + json.dumps(fixture("cloud_azure.json"), separators=(",", ":")),
            "target=copy1 path=/VmAgent " + json.dumps(fixture("vm_vault_archive.json"), separators=(",", ":")),
        ])

    def test_api_error_on_copy_exit_3_no_output(self):
        rc, out, err, fake = run_cli(COPY_ARGS, {"/PublicCloud": public_cloud,
                                                 "/VmAgent": RuntimeError("HTTP 500: boom")})
        self.assertEqual((rc, out, err), (3, "", "error: HTTP 500: boom\n"))
        self.assertEqual(fake.endpoints, ["/PublicCloud", "/VmAgent"])


class TestCloudCopyEngine(unittest.TestCase):
    def payloads(self, *specs, **kw):
        rc, _, err, fake = cloud_run(*specs, **kw)
        self.assertEqual(rc, 0, err)
        return fake.calls

    def test_copy_uses_vm_request_at_vbr_block_gen(self):
        calls = self.payloads("platform=aws", "", platform="aws")
        self.assertEqual([p for p, _ in calls], ["/PublicCloud", "/VmAgent", "/VmAgent"])
        # VBR writes the copy: AWS 30 (not the appliance's 25), Azure 10
        self.assertEqual([c["blockGenerationDays"] for _, c in calls[1:]], [30, 10])
        for _, c in calls[1:]:
            self.assertEqual((c["useVDV"], c["ObjectStorage"], c["isCapTierVDCV"]), (True, True, True))

    def test_source_data_and_compression_inherited(self):
        src = ["--change", "2", "--reduction", "40", "--growth", "10"]
        (_, primary), (_, copy) = self.payloads("", extra=src)
        self.assertEqual((copy["sourceTB"], copy["ChangeRate"], copy["Reduction"]), (31.9, 2, 40))
        self.assertEqual((copy["GrowthRatePercent"], copy["GrowthRateScopeYears"]), (10, 0))
        self.assertEqual(primary["CompressionPercent"], 40)

    def test_reduction_set_in_spec(self):
        (_, primary), (_, copy) = self.payloads("reduction=30", extra=["--reduction", "40"])
        self.assertEqual((primary["CompressionPercent"], copy["Reduction"]), (40, 30))

    def test_decimal_source_unit_inherited_after_conversion(self):
        (_, primary), (_, copy) = self.payloads("", extra=["--source-unit", "tb"])
        self.assertEqual((primary["VmSourceTb"], copy["sourceTB"]), (29.0129, 29.0129))

    def test_copy_policy_takes_cli_defaults_not_primarys(self):
        _, (_, copy) = self.payloads("", platform="aws", extra=["--days", "90"] + GFS)
        self.assertEqual((copy["retention"]["days"], copy["immutablePerfDays"]), (30, 30))
        self.assertEqual((copy["Weeklies"], copy["Monthlies"], copy["Yearlies"]), (0, 0, 0))
        self.assertEqual(copy["blockGenerationDays"], 10)  # platform azure
        self.assertFalse(copy["archiveTierEnabled"])

    def test_archive_copy_of_aws_primary_defaults_to_azure(self):
        _, (_, copy) = self.payloads("months=6,archive", platform="aws")
        self.assertEqual((copy["archiveTierEnabled"], copy["archiveTierDays"], copy["immutableCapDays"]),
                         (True, 90, 180))


class TestCloudCopyRules(unittest.TestCase):
    def assertRejected(self, *specs, contains=(), **kw):
        rc, out, err, fake = cloud_run(*specs, **kw)
        self.assertEqual((rc, out, fake.calls), (2, "", []), err)
        for c in contains:
            self.assertIn(c, err)
        return err

    def test_archive_requires_azure(self):
        self.assertRejected("months=6,archive,platform=aws",
                            contains=["error: copy1: Vault Archive needs an Azure-edition Vault performance tier"])

    def test_vm_rules_apply(self):
        # a cloud copy is a VBR job, so it follows the vm rules: immut >= 30 and <= days
        self.assertRejected("immut=60", contains=["error: copy1: days (30) must be >= immut (60)"])
        self.assertRejected("immut=20", contains=["error: copy1: immut must be >= 30"])
        self.assertRejected("archive", contains=["error: copy1: Vault Archive needs weeks>=26 or months>=6 or years>=1"])
        self.assertRejected("months=6,archive,archive-days=60", contains=["copy1: archive-days must be >= 90"])
        self.assertRejected("months=6,archive,archive-immut=90", contains=["copy1: archive-immut must be >= 180"])

    def test_source_data_keys_rejected(self):
        for key in ("tb=10", "change=2", "growth=5", "forecast-years=2", "source-unit=tb"):
            self.assertRejected(key, contains=["error: copy1: ", key.split("=")[0], "inherit"])

    def test_unknown_key(self):
        self.assertRejected("window=4", contains=["error: copy1: unknown copy key 'window'"])

    def test_every_target_checked_one_line_each(self):
        err = self.assertRejected("days=20", "platform=aws,months=6,archive", extra=["--days", "20"])
        lines = err.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("error: primary: --days must be >= 30"))
        self.assertTrue(lines[1].startswith("error: copy1: days must be >= 30"))
        self.assertTrue(lines[2].startswith("error: copy2: Vault Archive needs an Azure-edition"))

    def test_copy_immut_still_accepted(self):
        # the primary has no --immut; a cloud copy is a VBR job and keeps its immut key
        rc, _, err, fake = cloud_run("days=60,immut=60")
        self.assertEqual(rc, 0, err)
        _, (_, copy) = fake.calls
        self.assertEqual((copy["retention"]["days"], copy["immutablePerfDays"]), (60, 60))

    def test_primary_archive_still_points_to_copy(self):
        err = self.assertRejected("months=6,archive", extra=["--archive"])
        self.assertIn('error: primary: cloud has no Vault Archive', err)


class TestCloudCopyPoints(unittest.TestCase):
    def test_hybrid_call_for_primary_only(self):
        rc, _, err, fake = cloud_run("platform=aws", "", platform="aws", extra=["--points"])
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/PublicCloud", "/VmAgent", "/VmAgent", "/VmAgent"])
        self.assertEqual([p["blockGenerationDays"] for _, p in fake.calls[1:]], [25, 30, 10])

    def test_points_block_per_target(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        _, cloud_out, _, _ = run_cli(["cloud", "--platform", "azure", "--tb", "31.9"] + GFS + ["--points"],
                                     RESPONSES)
        primary_tiers = cloud_out.splitlines()[1:-1]
        self.assertEqual(lines[0], PRIMARY_LINE)
        self.assertEqual(lines[1:1 + len(primary_tiers)], primary_tiers)
        i = lines.index(COPY1_LINE)
        self.assertTrue(lines[i + 1].startswith("performance("))
        self.assertTrue(lines[i + 2].startswith("archive(12pts,28.89TB): "))
        self.assertEqual(lines[-2], "total vault_tb=61.2 archive_tb=28.9")
        self.assertTrue(lines[-1].startswith("(D1-D6x0.16"))

    def test_drift_stays_on_primary_line(self):
        def drifting(payload):
            body = fixture(vm_agent(payload))
            if payload["blockGenerationDays"] == 10 and not payload["archiveTierEnabled"]:
                body["data"]["totalStorageTB"] += 0.5
            return body
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points"], {"/PublicCloud": public_cloud, "/VmAgent": drifting})
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], PRIMARY_LINE + " points_drift_tb=0.5")
        self.assertNotIn("points_drift_tb", out.split("\n", 1)[1])

    def test_dry_run_labels_points_request(self):
        rc, out, _, fake = run_cli(COPY_ARGS + ["--points", "--dry-run"], RESPONSES)
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        prefixes = ["target=primary path=/PublicCloud ", "target=primary path=/VmAgent ",
                    "target=copy1 path=/VmAgent "]
        self.assertEqual(len(lines), 3)
        for line, prefix in zip(lines, prefixes):
            self.assertTrue(line.startswith(prefix), line)
        self.assertEqual(json.loads(lines[1][len(prefixes[1]):])["archiveTierEnabled"], False)
        self.assertEqual(json.loads(lines[2][len(prefixes[2]):])["archiveTierEnabled"], True)

    def test_raw_labels_points_response(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points", "--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual([line.split(" {", 1)[0] for line in out.splitlines()],
                         ["target=primary path=/PublicCloud", "target=primary path=/VmAgent",
                          "target=copy1 path=/VmAgent"])

    def test_json_points_per_target(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points", "--format", "json"], RESPONSES)
        doc = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertTrue(doc["targets"][0]["points"][0].startswith("performance("))
        self.assertTrue(doc["targets"][1]["points"][1].startswith("archive(12pts"))


if __name__ == "__main__":
    unittest.main()
