"""--forecast-years N: the sizing period, one row per year (single primary, no copies).

Each year y = 1..N sends one request with the source grown for y years and GFS
capped at weeks = min(W, 52y), months = min(M, 12y), years = min(Y, y). The
fake transport answers every year with the same fixture, so these tests pin the
requests and the rendering, not the figures (live_cases.json pins those).
"""
import json
import unittest

from fake_transport import golden, run_cli

VM = ["vm", "--tb", "100", "--days", "35", "--weeks", "5", "--months", "12", "--years", "7",
      "--growth", "10", "--archive"]
VM_ROW = "vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33"
CLOUD = {"/PublicCloud": "cloud_azure.json"}
HARDENED = {"/VmAgent": "vm_hardened.json"}


def gfs_sent(call):
    """(weeks, months, years, projection years) from one recorded request, checking that
    every field of the engine that carries them agrees."""
    path, p = call
    if path == "/Unstructured":
        c = p["primaryCopy"]
        return (c["retentionWeeks"], c["retentionMonths"], c["retentionYears"],
                p["sourceData"]["projectionYears"])
    if path == "/PublicCloud":
        g = p["VmObjectRetention"]["Gfs"]
        return g["Weeks"], g["Months"], g["Years"], p["GrowthRateScopeYears"]
    g = p["retention"]["gfs"]
    assert (p["Weeklies"], p["Monthlies"], p["Yearlies"]) == (g["weeks"], g["months"], g["years"])
    assert p["retention"]["isGfsDefined"] == g["isDefined"] == any((g["weeks"], g["months"], g["years"]))
    return g["weeks"], g["months"], g["years"], p["GrowthRateScopeYears"]


class TestYearRequests(unittest.TestCase):
    def test_issue_example_caps_yearlies_per_year(self):
        rc, out, err, fake = run_cli(VM + ["--forecast-years", "3"])
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(5, 12, 1, 1), (5, 12, 2, 2), (5, 12, 3, 3)])
        self.assertEqual(out.splitlines(), [
            f"year=1 gfs=5w/12m/1y {VM_ROW}",
            f"year=2 gfs=5w/12m/2y {VM_ROW}",
            f"year=3 gfs=5w/12m/3y {VM_ROW}",
        ])

    def test_weeks_capped_at_52_per_year(self):
        _, _, _, fake = run_cli(["vm", "--tb", "10", "--weeks", "60", "--forecast-years", "2"])
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(52, 0, 0, 1), (60, 0, 0, 2)])

    def test_months_capped_at_12_per_year(self):
        _, _, _, fake = run_cli(["vm", "--tb", "10", "--months", "18", "--forecast-years", "2"])
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(0, 12, 0, 1), (0, 18, 0, 2)])

    def test_values_under_the_cap_are_kept(self):
        _, _, _, fake = run_cli(["vm", "--tb", "10", "--weeks", "4", "--months", "6", "--years", "1",
                                 "--forecast-years", "2"])
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(4, 6, 1, 1), (4, 6, 1, 2)])

    def test_no_gfs_stays_off(self):
        _, out, _, fake = run_cli(["vm", "--tb", "10", "--forecast-years", "2"])
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(0, 0, 0, 1), (0, 0, 0, 2)])
        self.assertTrue(out.startswith("year=1 gfs=0w/0m/0y vault_tb="))

    def test_daily_immutability_and_archive_unchanged(self):
        _, _, _, today = run_cli(VM)
        _, _, _, fake = run_cli(VM + ["--forecast-years", "2"])
        keep = ("days", "immutablePerfDays", "immutableCapDays", "archiveTierEnabled", "archiveTierDays",
                "archiveTierStandalone", "sourceTB", "GrowthRatePercent", "blockGenerationDays")
        for _, p in fake.calls:
            self.assertEqual({k: p[k] for k in keep}, {k: today.calls[0][1][k] for k in keep})

    def test_nas_caps_and_projection(self):
        rc, out, _, fake = run_cli(["nas", "--tb", "50", "--weeks", "4", "--months", "12", "--years", "5",
                                    "--forecast-years", "2"])
        self.assertEqual(rc, 0)
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(4, 12, 1, 1), (4, 12, 2, 2)])
        self.assertEqual(out.splitlines()[1], "year=2 gfs=4w/12m/2y vault_tb=60.8 vault_tb_m1=54.0 "
                                              "gfs_tb=0.0 puts_mo=910/2504")

    def test_cloud_caps_and_projection(self):
        rc, out, _, fake = run_cli(["cloud", "--platform", "azure", "--tb", "31.9", "--weeks", "5",
                                    "--months", "12", "--years", "3", "--forecast-years", "2"], CLOUD)
        self.assertEqual(rc, 0)
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(5, 12, 1, 1), (5, 12, 2, 2)])
        self.assertEqual(out.splitlines()[0], "year=1 gfs=5w/12m/1y vault_tb=37.5 platform=azure")

    def test_hardened_without_capacity(self):
        rc, out, _, fake = run_cli(["vm", "--repo", "hardened", "--tb", "31.9", "--years", "3",
                                    "--forecast-years", "2"], HARDENED)
        self.assertEqual(rc, 0)
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(0, 0, 1, 1), (0, 0, 2, 2)])
        self.assertEqual(fake.calls[0][1]["ObjectStorage"], False)
        self.assertEqual(out.splitlines()[1], "year=2 gfs=0w/0m/2y repo=hardened local_tb=33.4 workspace_tb=10.9")


class TestYearOutput(unittest.TestCase):
    def test_json_is_one_array_of_rows(self):
        rc, out, _, _ = run_cli(VM + ["--forecast-years", "2", "--format", "json"])
        self.assertEqual(rc, 0)
        self.assertEqual(len(out.splitlines()), 1)
        rows = json.loads(out)
        self.assertEqual([(r["year"], r["gfs"]) for r in rows], [(1, "5w/12m/1y"), (2, "5w/12m/2y")])
        self.assertEqual(rows[0]["vault_tb"], 23.8)
        self.assertEqual(list(rows[0])[:3], ["year", "gfs", "vault_tb"])

    def test_dry_run_labels_each_request_by_year(self):
        rc, out, _, fake = run_cli(VM + ["--forecast-years", "2", "--dry-run"])
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        self.assertEqual([line.split(" ", 1)[0] for line in lines], ["year=1", "year=2"])
        self.assertEqual(json.loads(lines[1].split(" ", 1)[1])["Yearlies"], 2)

    def test_raw_labels_each_response_by_year(self):
        rc, out, _, _ = run_cli(VM + ["--forecast-years", "2", "--raw"])
        self.assertEqual(rc, 0)
        self.assertEqual([line.split(" ", 1)[0] for line in out.splitlines()], ["year=1", "year=2"])

    def test_one_year_still_labels_the_row(self):
        _, out, _, fake = run_cli(VM + ["--forecast-years", "1"])
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(out, f"year=1 gfs=5w/12m/1y {VM_ROW}\n")


class TestForecastZeroUnchanged(unittest.TestCase):
    """--forecast-years 0, typed, matches the golden files captured without it."""
    VM_ARGS = ["vm", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3", "--archive"]

    def test_vm_dry_run(self):
        _, out, _, _ = run_cli(self.VM_ARGS + ["--forecast-years", "0", "--dry-run"])
        self.assertEqual(out, golden("vm_archive_dry_run.json"))

    def test_vm_points(self):
        _, out, _, _ = run_cli(self.VM_ARGS + ["--forecast-years", "0", "--points"])
        self.assertEqual(out, golden("vm_archive_points.txt"))

    def test_nas_dry_run(self):
        _, out, _, _ = run_cli(["nas", "--tb", "50", "--forecast-years", "0", "--dry-run"])
        self.assertEqual(out, golden("nas_default_dry_run.json"))


class TestForecastRules(unittest.TestCase):
    def rejected(self, argv, msg, responses=None):
        rc, out, err, fake = run_cli(argv, responses)
        self.assertEqual((rc, out, fake.calls), (2, "", []), argv)
        self.assertIn(msg, err)
        return err

    def test_range(self):
        for n in ("-1", "11"):
            for cmd in (["vm", "--tb", "10"], ["nas", "--tb", "10"],
                        ["cloud", "--platform", "azure", "--tb", "10"]):
                self.rejected(cmd + ["--forecast-years", n], "--forecast-years must be 0-10")

    def test_ten_is_allowed(self):
        rc, out, _, fake = run_cli(["vm", "--tb", "10", "--forecast-years", "10"])
        self.assertEqual((rc, len(fake.calls), len(out.splitlines())), (0, 10, 10))

    def test_copy_not_supported_yet(self):
        err = self.rejected(["vm", "--tb", "10", "--forecast-years", "2", "--copy", "days=60"],
                            "--copy isn't supported with --forecast-years yet")
        self.assertEqual(err, "error: primary: --copy isn't supported with --forecast-years yet\n")

    def test_sobr_not_supported_yet(self):
        self.rejected(["vm", "--repo", "hardened", "--tb", "10", "--capacity", "move", "--forecast-years", "2"],
                      "a SOBR (--repo hardened --capacity) isn't supported with --forecast-years yet")

    def test_points_not_supported_yet(self):
        self.rejected(["vm", "--tb", "10", "--forecast-years", "2", "--points"],
                      "--points isn't supported with --forecast-years yet")
        self.rejected(["cloud", "--platform", "azure", "--tb", "10", "--forecast-years", "2", "--points"],
                      "--points isn't supported with --forecast-years yet", CLOUD)

    def test_every_year_is_checked(self):
        # Vault rules are reported once, not once per year
        err = self.rejected(["vm", "--tb", "10", "--days", "14", "--forecast-years", "3"], "days must be >= 30")
        self.assertEqual(len(err.splitlines()), 1)
        self.assertEqual(err.count("days must be >= 30"), 1)


if __name__ == "__main__":
    unittest.main()
