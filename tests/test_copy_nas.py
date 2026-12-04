"""Backup copy jobs (`--copy`) on nas, through the CLI entry point with a fake transport.

Fixtures are live responses: nas_vault.json is `nas --tb 50` (60.75),
nas_vault_m12_aws.json is `nas --tb 50 --months 12 --platform aws` (78.75).
"""
import json
import unittest

from fake_transport import fixture, run_cli


def by_months(payload):
    """Answer /Unstructured with the GFS fixture when the request keeps monthlies."""
    return "nas_vault_m12_aws.json" if payload["primaryCopy"]["retentionMonths"] else "nas_vault.json"


RESPONSES = {"/Unstructured": by_months}
COPY_ARGS = ["nas", "--tb", "50", "--copy", "months=12,platform=aws"]
PRIMARY_LINE = "target=primary platform=azure vault_tb=60.8 vault_tb_m1=54.0 gfs_tb=0.0 puts_mo=910/2504"
COPY1_LINE = "target=copy1 platform=aws vault_tb=78.8 vault_tb_m1=72.0 gfs_tb=13.5 puts_mo=910/914"


def copy_run(*specs, extra=(), responses=RESPONSES):
    argv = ["nas", "--tb", "50"] + list(extra)
    for s in specs:
        argv += ["--copy", s]
    return run_cli(argv, responses)


class TestNasCopyOutput(unittest.TestCase):
    def test_text_one_line_per_target_then_total(self):
        rc, out, err, fake = run_cli(COPY_ARGS, RESPONSES)
        self.assertEqual((rc, err), (0, ""))
        # 60.75 + 78.75 = 139.5; NAS has no Vault Archive, so no archive_tb in the total
        self.assertEqual(out, f"{PRIMARY_LINE}\n{COPY1_LINE}\ntotal vault_tb=139.5\n")
        self.assertEqual(fake.endpoints, ["/Unstructured", "/Unstructured"])

    def test_json(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual(doc["targets"][1], {
            "target": "copy1", "platform": "aws", "vault_tb": 78.8, "vault_tb_m1": 72.0,
            "gfs_tb": 13.5, "puts_mo": [910, 914]})
        self.assertEqual(doc["targets"][0]["target"], "primary")
        self.assertEqual(doc["total"], {"vault_tb": 139.5})

    def test_dry_run_labels_each_request(self):
        rc, out, _, fake = run_cli(COPY_ARGS + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        for line, name, bg in zip(lines, ("primary", "copy1"), (10, 30)):
            prefix = f"target={name} path=/Unstructured "
            self.assertTrue(line.startswith(prefix), line)
            self.assertEqual(json.loads(line[len(prefix):])["blockGenerationDays"], bg)

    def test_raw_labels_each_response(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines(), [
            "target=primary path=/Unstructured " + json.dumps(fixture("nas_vault.json"), separators=(",", ":")),
            "target=copy1 path=/Unstructured "
            + json.dumps(fixture("nas_vault_m12_aws.json"), separators=(",", ":"))])

    def test_points_rejected_with_copies(self):
        rc, out, err, fake = run_cli(COPY_ARGS + ["--points"], RESPONSES)
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertIn("--points is only supported for vm", err)

    def test_api_error_on_copy_exit_3_no_output(self):
        calls = []

        def second_fails(payload):
            calls.append(payload)
            return RuntimeError("HTTP 500: boom") if len(calls) == 2 else by_months(payload)

        rc, out, err, fake = run_cli(COPY_ARGS, {"/Unstructured": second_fails})
        self.assertEqual((rc, out, err), (3, "", "error: HTTP 500: boom\n"))


class TestNasCopyInheritance(unittest.TestCase):
    def payloads(self, *specs, extra=()):
        rc, _, err, fake = copy_run(*specs, extra=extra)
        self.assertEqual(rc, 0, err)
        return [p for _, p in fake.calls]

    def test_source_data_inherited(self):
        src = ["--type", "object", "--items-m", "7", "--sources", "3", "--change", "2",
               "--reduction", "20", "--growth", "10"]
        primary, copy = self.payloads("days=60", extra=src)
        self.assertEqual(copy["sourceData"], primary["sourceData"])
        self.assertEqual(copy["sourceData"], {
            "sourceType": 1, "sourceDataTB": 50.0, "itemsCountM": 7, "sourcesCount": 3,
            "dataReductionPct": 20, "dailyChangeRatePct": 2, "yoYGrowthPct": 10, "projectionYears": 0})

    def test_default_items_follow_inherited_size(self):
        _, copy = self.payloads("", extra=["--source-unit", "tb"])
        # 50 TB / 1.0995 = 45.4747 TiB; items default to int(tb) like the UI
        self.assertEqual((copy["sourceData"]["sourceDataTB"], copy["sourceData"]["itemsCountM"]), (45.4747, 45))

    def test_reduction_set_in_spec(self):
        primary, copy = self.payloads("reduction=30", extra=["--reduction", "20"])
        self.assertEqual((primary["sourceData"]["dataReductionPct"], copy["sourceData"]["dataReductionPct"]),
                         (20, 30))

    def test_policy_defaults_not_borrowed_from_primary(self):
        primary_policy = ["--days", "60", "--weeks", "4", "--months", "12", "--years", "1",
                          "--immut", "45", "--platform", "aws", "--window", "12"]
        _, copy = self.payloads("", extra=primary_policy)
        self.assertEqual(copy["primaryCopy"], {
            "repo": {"repoMedia": 1, "immutability": True, "immutabilityDays": 30},
            "retentionDays": 30, "retentionWeeks": 0, "retentionMonths": 0, "retentionYears": 0,
            "incBackupWindowHours": 8})
        self.assertEqual(copy["blockGenerationDays"], 10)  # platform azure
        self.assertEqual(copy["archiveCopy"], {"copyToArchive": False})

    def test_every_policy_key(self):
        _, copy = self.payloads("days=45,weeks=4,months=12,years=2,immut=40,platform=aws")
        pc = copy["primaryCopy"]
        self.assertEqual((pc["retentionDays"], pc["retentionWeeks"], pc["retentionMonths"],
                          pc["retentionYears"], pc["repo"]["immutabilityDays"]), (45, 4, 12, 2, 40))
        self.assertEqual(copy["blockGenerationDays"], 30)


class TestNasCopyChecking(unittest.TestCase):
    def assertRejected(self, *specs, extra=(), contains=()):
        rc, out, err, fake = copy_run(*specs, extra=extra)
        self.assertEqual((rc, out, fake.calls), (2, "", []), err)
        for c in contains:
            self.assertIn(c, err)
        return err

    def test_archive_keys_rejected(self):
        for key in ("archive", "archive-days=120", "archive-immut=200", "standalone"):
            self.assertRejected(key, contains=["error: copy1: ", key.split("=")[0], "NAS has no Vault Archive"])

    def test_source_data_keys_rejected(self):
        for key in ("tb=10", "source-unit=tb", "change=2", "growth=5", "forecast-years=2",
                    "type=object", "items-m=5", "sources=2"):
            self.assertRejected(key, contains=["error: copy1: ", key.split("=")[0], "inherit"])

    def test_unknown_key(self):
        self.assertRejected("dayz=40", contains=["error: copy1: ", "unknown copy key 'dayz'"])

    def test_nas_rules_per_target(self):
        self.assertRejected("immut=20", contains=["error: copy1: immut must be >= 30"])
        self.assertRejected("days=0", contains=["error: copy1: days must be >= 1"])

    def test_immut_may_exceed_days(self):
        rc, _, err, fake = copy_run("days=30,immut=180")
        self.assertEqual((rc, err), (0, ""))
        pc = fake.calls[1][1]["primaryCopy"]
        self.assertEqual((pc["retentionDays"], pc["repo"]["immutabilityDays"]), (30, 180))

    def test_reject_and_rule_error_on_one_line(self):
        err = self.assertRejected("archive,immut=20")
        self.assertEqual(err.splitlines(), [
            "error: copy1: archive: NAS has no Vault Archive, so a nas copy takes no archive keys; "
            "immut must be >= 30 days (Vault minimum)"])

    def test_bad_days_does_not_drop_immut_rule(self):
        err = self.assertRejected("days=abc,immut=20")
        self.assertEqual(err.splitlines(), [
            "error: copy1: days must be an integer, got 'abc'; immut must be >= 30 days (Vault minimum)"])

    def test_every_target_checked_one_line_each(self):
        err = self.assertRejected("immut=20", "archive", extra=["--immut", "20"])
        lines = err.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("error: primary: --immut must be >= 30"))
        self.assertTrue(lines[1].startswith("error: copy1: immut must be >= 30"))
        self.assertTrue(lines[2].startswith("error: copy2: "))


if __name__ == "__main__":
    unittest.main()
