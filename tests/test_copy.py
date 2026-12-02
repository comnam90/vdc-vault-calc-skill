"""Backup copy jobs (`--copy`) on vm, through the CLI entry point with a fake transport.

Fixtures are live responses: vm_vault_30d.json is `vm --tb 31.9` (23.0),
vm_vault_archive.json is `vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive`
(23.8 / 28.9). The copy case below is the same pair sized in one command, and is
the copy case in the weekly live job.
"""
import json
import unittest

from fake_transport import fixture, run_cli


def by_archive(payload):
    """Answer /VmAgent with the archive fixture when the request enables archive."""
    return "vm_vault_archive.json" if payload["archiveTierEnabled"] else "vm_vault_30d.json"


RESPONSES = {"/VmAgent": by_archive}
COPY_ARGS = ["vm", "--tb", "31.9", "--copy", "weeks=5,months=12,years=3,archive"]
PRIMARY_LINE = ("target=primary platform=azure vault_tb=23.0 archive_tb=0.0 immut_overhead_tb=1.6 "
                "puts_k_mo_perf=12711/3122 puts_k_mo_arch=0.0/0.0")
COPY1_LINE = ("target=copy1 platform=azure vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 "
              "puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33")


def copy_run(*specs, extra=(), responses=RESPONSES):
    argv = ["vm", "--tb", "31.9"] + list(extra)
    for s in specs:
        argv += ["--copy", s]
    return run_cli(argv, responses)


class TestCopyOutput(unittest.TestCase):
    def test_text_one_line_per_target_then_total(self):
        rc, out, err, fake = run_cli(COPY_ARGS, RESPONSES)
        self.assertEqual((rc, err), (0, ""))
        # 22.968 + 23.7655 = 46.7335 -> 46.7 (summing the rounded parts would give 46.8)
        self.assertEqual(out, f"{PRIMARY_LINE}\n{COPY1_LINE}\ntotal vault_tb=46.7 archive_tb=28.9\n")
        self.assertEqual(fake.endpoints, ["/VmAgent", "/VmAgent"])

    def test_total_has_no_archive_when_no_target_archives(self):
        rc, out, _, _ = copy_run("days=60")
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[-1], "total vault_tb=45.9")

    def test_json(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual([t["target"] for t in doc["targets"]], ["primary", "copy1"])
        self.assertEqual(doc["targets"][1], {
            "target": "copy1", "platform": "azure", "vault_tb": 23.8, "archive_tb": 28.9,
            "immut_overhead_tb": 1.6, "puts_k_mo_perf": [12711, 3122], "puts_k_mo_arch": [2.5, 3.33]})
        self.assertEqual(doc["total"], {"vault_tb": 46.7, "archive_tb": 28.9})
        self.assertEqual(out.count("\n"), 1)

    def test_dry_run_labels_each_request(self):
        rc, out, _, fake = run_cli(COPY_ARGS + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        for line, name, archive in zip(lines, ("primary", "copy1"), (False, True)):
            prefix = f"target={name} path=/VmAgent "
            self.assertTrue(line.startswith(prefix), line)
            self.assertEqual(json.loads(line[len(prefix):])["archiveTierEnabled"], archive)

    def test_raw_labels_each_response(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "target=primary path=/VmAgent "
                         + json.dumps(fixture("vm_vault_30d.json"), separators=(",", ":")))
        self.assertEqual(lines[1], "target=copy1 path=/VmAgent "
                         + json.dumps(fixture("vm_vault_archive.json"), separators=(",", ":")))

    def test_points_block_per_target(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], PRIMARY_LINE)
        self.assertTrue(lines[1].startswith("performance("))
        i = lines.index(COPY1_LINE)
        self.assertTrue(lines[i + 1].startswith("performance("))
        self.assertTrue(lines[i + 2].startswith("archive(12pts,28.89TB): "))
        self.assertEqual(lines[-2], "total vault_tb=46.7 archive_tb=28.9")
        self.assertTrue(lines[-1].startswith("(D1-D6x0.16"))
        self.assertEqual(sum(line.startswith("(D1") for line in lines), 1)

    def test_points_json_per_target(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points", "--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertTrue(doc["targets"][1]["points"][1].startswith("archive(12pts"))
        self.assertNotIn("points", doc["total"])

    def test_api_error_on_copy_exit_3_no_output(self):
        calls = []

        def second_fails(payload):
            calls.append(payload)
            if len(calls) == 2:
                return RuntimeError("HTTP 500: boom")
            return by_archive(payload)

        rc, out, err, fake = run_cli(COPY_ARGS, {"/VmAgent": second_fails})
        self.assertEqual((rc, out, err), (3, "", "error: HTTP 500: boom\n"))
        self.assertEqual(len(fake.calls), 2)


class TestCopyInheritance(unittest.TestCase):
    def payloads(self, *specs, extra=()):
        rc, _, err, fake = copy_run(*specs, extra=extra)
        self.assertEqual(rc, 0, err)
        return [p for _, p in fake.calls]

    def test_source_data_and_reduction_inherited(self):
        src = ["--change", "2", "--reduction", "40", "--growth", "10", "--forecast-years", "3"]
        primary, copy = self.payloads("days=60", extra=src)
        for k in ("sourceTB", "ChangeRate", "Reduction", "GrowthRatePercent", "GrowthRateScopeYears"):
            self.assertEqual(copy[k], primary[k], k)
        self.assertEqual((copy["ChangeRate"], copy["Reduction"], copy["GrowthRatePercent"]), (2, 40, 10))

    def test_decimal_source_unit_inherited_after_conversion(self):
        _, copy = self.payloads("", extra=["--source-unit", "tb"])
        self.assertEqual(copy["sourceTB"], 29.0129)  # 31.9 TB / 1.0995

    def test_reduction_set_in_spec(self):
        primary, copy = self.payloads("reduction=30", extra=["--reduction", "40"])
        self.assertEqual((primary["Reduction"], copy["Reduction"]), (40, 30))

    def test_policy_defaults_not_borrowed_from_primary(self):
        primary_policy = ["--days", "60", "--weeks", "4", "--months", "12", "--years", "1",
                          "--immut", "45", "--platform", "aws"]
        _, copy = self.payloads("", extra=primary_policy)
        self.assertEqual(copy["retention"]["days"], 30)
        self.assertEqual((copy["Weeklies"], copy["Monthlies"], copy["Yearlies"]), (0, 0, 0))
        self.assertFalse(copy["retention"]["isGfsDefined"])
        self.assertEqual(copy["immutablePerfDays"], 30)
        self.assertEqual(copy["blockGenerationDays"], 10)  # platform azure
        self.assertFalse(copy["archiveTierEnabled"])

    def test_archive_defaults(self):
        _, copy = self.payloads("months=6,archive")
        self.assertEqual((copy["archiveTierEnabled"], copy["archiveTierDays"],
                          copy["immutableCapDays"], copy["archiveTierStandalone"]), (True, 90, 180, False))

    def test_every_policy_key(self):
        _, copy = self.payloads("days=45,weeks=4,months=12,years=2,immut=40,platform=azure,"
                                "archive,archive-days=120,archive-immut=200,standalone")
        self.assertEqual(copy["retention"]["days"], 45)
        self.assertEqual(copy["retention"]["gfs"], {"isDefined": True, "weeks": 4, "months": 12, "years": 2})
        self.assertEqual(copy["immutablePerfDays"], 40)
        self.assertEqual((copy["archiveTierDays"], copy["immutableCapDays"], copy["archiveTierStandalone"]),
                         (120, 200, True))

    def test_platform_sets_copy_block_generation(self):
        payloads = self.payloads("platform=aws", "platform=azure", extra=["--platform", "azure"])
        self.assertEqual([p["blockGenerationDays"] for p in payloads], [10, 30, 10])

    def test_targets_sent_in_order(self):
        payloads = self.payloads("days=40", "days=50", "days=60")
        self.assertEqual([p["retention"]["days"] for p in payloads], [30, 40, 50, 60])

    def test_targets_named_in_declaration_order(self):
        rc, out, _, _ = copy_run("days=40", "days=50")
        self.assertEqual(rc, 0)
        self.assertEqual([line.split()[0] for line in out.splitlines()],
                         ["target=primary", "target=copy1", "target=copy2", "total"])


class TestCopyChecking(unittest.TestCase):
    def assertRejected(self, *specs, extra=(), contains=()):
        rc, out, err, fake = copy_run(*specs, extra=extra)
        self.assertEqual((rc, out, fake.calls), (2, "", []), err)
        for c in contains:
            self.assertIn(c, err)
        return err

    def test_unknown_key(self):
        self.assertRejected("dayz=40", contains=["error: copy1: ", "dayz"])

    def test_source_data_keys_rejected(self):
        for key in ("tb=10", "change=2", "growth=5", "forecast-years=2", "source-unit=tb"):
            self.assertRejected(key, contains=["error: copy1: ", key.split("=")[0], "inherit"])

    def test_bad_values(self):
        self.assertRejected("days=abc", contains=["error: copy1: ", "days"])
        self.assertRejected("platform=gcp", contains=["error: copy1: ", "platform"])
        self.assertRejected("days", contains=["error: copy1: ", "days"])
        self.assertRejected("archive=yes", contains=["error: copy1: ", "archive"])
        self.assertRejected("days=40,days=50", contains=["error: copy1: ", "days"])

    def test_vault_rules_per_target(self):
        self.assertRejected("days=20", contains=["error: copy1: days must be >= 30"])
        self.assertRejected("immut=20", contains=["error: copy1: immut must be >= 30"])
        self.assertRejected("archive", contains=["error: copy1: Vault Archive needs weeks>=26 or months>=6 or years>=1"])
        self.assertRejected("months=6,archive,archive-days=60", contains=["copy1: archive-days must be >= 90"])
        self.assertRejected("months=6,archive,archive-immut=90", contains=["copy1: archive-immut must be >= 180"])

    def test_archive_requires_azure_on_copy(self):
        self.assertRejected("months=6,archive,platform=aws",
                            contains=["error: copy1: Vault Archive needs an Azure-edition Vault performance tier"])

    def test_every_target_checked_one_line_each(self):
        err = self.assertRejected("days=20", "days=40", "platform=aws,months=6,archive",
                                  extra=["--immut", "20"])
        lines = err.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("error: primary: --immut must be >= 30"))
        self.assertTrue(lines[1].startswith("error: copy1: days must be >= 30"))
        self.assertTrue(lines[2].startswith("error: copy3: Vault Archive needs an Azure-edition"))

    def test_spec_and_rule_errors_reported_together(self):
        err = self.assertRejected("dayz=40", "days=20")
        self.assertEqual(len(err.splitlines()), 2)

    def test_spec_error_does_not_hide_rule_errors_on_same_target(self):
        err = self.assertRejected("dayz=40,immut=20")
        self.assertEqual(err.splitlines(), [
            "error: copy1: unknown copy key 'dayz' (allowed: days, weeks, months, years, immut, platform, "
            "reduction, archive, archive-days, archive-immut, standalone); "
            "immut must be >= 30 days (Vault minimum)"])

    def test_rule_errors_about_a_bad_key_are_dropped(self):
        # days falls back to its default when its value is bad; don't blame the default
        err = self.assertRejected("days=abc,immut=60,months=6,archive,archive-days=60")
        lines = err.splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("days must be an integer, got 'abc'", err)
        self.assertNotIn("days (30) must be >= immut", err)
        self.assertIn("archive-days must be >= 90", err)  # a different key, still reported

    def test_bad_days_does_not_drop_rules_that_merely_say_days(self):
        err = self.assertRejected("days=abc,immut=20", "days=abc,months=6,archive,archive-immut=90")
        self.assertEqual(err.splitlines(), [
            "error: copy1: days must be an integer, got 'abc'; immut must be >= 30 days (Vault minimum)",
            "error: copy2: days must be an integer, got 'abc'; "
            "archive-immut must be >= 180 days (Vault Archive minimum)",
        ])

    def test_primary_errors_keep_flag_names(self):
        err = self.assertRejected("days=40,immut=60", extra=["--immut", "60"])
        self.assertEqual(err.splitlines(), [
            "error: primary: --days (30) must be >= --immut (60)",
            "error: copy1: days (40) must be >= immut (60)",
        ])


if __name__ == "__main__":
    unittest.main()
