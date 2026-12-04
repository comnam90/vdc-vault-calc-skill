"""--forecast-years N with backup copy jobs (--copy): each year sizes every target.

Each copy inherits the grown source and caps its own spec's GFS by the same
per-year rule as the primary. Output is grouped by year: one line per target,
then that year's total. The fake transport answers every year with the same
fixture, so these tests pin requests and rendering, not figures
(live_cases.json pins those).
"""
import json
import unittest

from fake_transport import golden, run_cli
from test_forecast import gfs_sent


def by_archive(payload):
    return "vm_vault_archive.json" if payload["archiveTierEnabled"] else "vm_vault_30d.json"


VM = {"/VmAgent": by_archive}
CLOUD = {"/PublicCloud": "cloud_azure.json", "/VmAgent": by_archive}
NAS = {"/Unstructured": "nas_vault.json"}
HARDENED = {"/VmAgent": lambda p: "vm_hardened.json" if not p["ObjectStorage"] else by_archive(p)}

ISSUE = ["vm", "--tb", "20", "--weeks", "5", "--forecast-years", "2", "--growth", "10",
         "--copy", "months=24,years=7,archive"]
PRIMARY = ("platform=azure vault_tb=23.0 archive_tb=0.0 immut_overhead_tb=1.6 "
           "puts_k_mo_perf=12711/3122 puts_k_mo_arch=0.0/0.0")
COPY1 = ("platform=azure vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 "
         "puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33")


class TestCopyOutputUnchangedWithoutForecast(unittest.TestCase):
    """Goldens captured before --copy worked with --forecast-years."""
    CASES = {
        "vm_copy_archive.txt": (["vm", "--tb", "31.9", "--weeks", "5", "--copy", "months=24,years=7,archive"], VM),
        "vm_copy_archive.json": (["vm", "--tb", "31.9", "--weeks", "5", "--copy", "months=24,years=7,archive",
                                  "--format", "json"], VM),
        "vm_copy_archive_dry_run.txt": (["vm", "--tb", "31.9", "--weeks", "5",
                                         "--copy", "months=24,years=7,archive", "--dry-run"], VM),
        "cloud_copy_archive.txt": (["cloud", "--platform", "azure", "--tb", "31.9", "--weeks", "5", "--months",
                                    "12", "--years", "3", "--copy", "months=12,years=3,archive"], CLOUD),
        "nas_copy.txt": (["nas", "--tb", "50", "--copy", "days=60,months=12"], NAS),
    }

    def test_byte_for_byte(self):
        for name, (argv, responses) in self.CASES.items():
            for extra in ([], ["--forecast-years", "0"]):
                rc, out, err, _ = run_cli(argv + extra, responses)
                self.assertEqual((rc, err), (0, ""), name)
                self.assertEqual(out, golden(name), (name, extra))


class TestYearGroups(unittest.TestCase):
    def test_issue_example_grouped_by_year(self):
        rc, out, err, fake = run_cli(ISSUE, VM)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.splitlines(), [
            f"target=primary year=1 gfs=5w/0m/0y {PRIMARY}",
            f"target=copy1 year=1 gfs=0w/12m/1y {COPY1}",
            "total year=1 vault_tb=46.7 archive_tb=28.9",
            f"target=primary year=2 gfs=5w/0m/0y {PRIMARY}",
            f"target=copy1 year=2 gfs=0w/24m/2y {COPY1}",
            "total year=2 vault_tb=46.7 archive_tb=28.9",
        ])

    def test_each_copy_caps_its_own_gfs(self):
        _, _, _, fake = run_cli(["vm", "--tb", "10", "--weeks", "60", "--forecast-years", "2",
                                 "--copy", "months=18", "--copy", "weeks=4,years=3"], VM)
        self.assertEqual([gfs_sent(c) for c in fake.calls], [
            (52, 0, 0, 1), (0, 12, 0, 1), (4, 0, 1, 1),
            (60, 0, 0, 2), (0, 18, 0, 2), (4, 0, 2, 2),
        ])

    def test_copies_inherit_migrated_history(self):
        rc, out, err, fake = run_cli(ISSUE + ["--migrated-years", "2"], VM)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual([gfs_sent(c) for c in fake.calls],
                         [(5, 0, 0, 1), (0, 24, 3, 1), (5, 0, 0, 2), (0, 24, 4, 2)])
        self.assertEqual([line.split(" ")[2] for line in out.splitlines() if line.startswith("target=copy1")],
                         ["gfs=0w/24m/3y", "gfs=0w/24m/4y"])

    def test_nas_and_cloud_copies_inherit_migrated_history(self):
        _, _, _, fake = run_cli(["nas", "--tb", "50", "--forecast-years", "1", "--migrated-years", "2",
                                 "--copy", "years=5"], NAS)
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(0, 0, 0, 1), (0, 0, 3, 1)])
        _, _, _, fake = run_cli(["cloud", "--platform", "azure", "--tb", "10", "--forecast-years", "1",
                                 "--migrated-years", "2", "--copy", "years=5"], CLOUD)
        self.assertEqual([gfs_sent(c) for c in fake.calls], [(0, 0, 0, 1), (0, 0, 3, 1)])

    def test_copies_inherit_the_grown_source(self):
        _, _, _, fake = run_cli(ISSUE, VM)
        for _, p in fake.calls:
            self.assertEqual((p["sourceTB"], p["GrowthRatePercent"]), (20, 10))

    def test_total_has_no_archive_when_no_target_archives(self):
        rc, out, _, _ = run_cli(["vm", "--tb", "10", "--forecast-years", "2", "--copy", "days=60"], VM)
        self.assertEqual(rc, 0)
        totals = [line for line in out.splitlines() if line.startswith("total")]
        self.assertEqual(totals, ["total year=1 vault_tb=45.9", "total year=2 vault_tb=45.9"])

    def test_cloud_primary_copy_on_vm_engine(self):
        rc, out, err, fake = run_cli(["cloud", "--platform", "azure", "--tb", "31.9", "--weeks", "5",
                                      "--months", "12", "--years", "3", "--forecast-years", "2",
                                      "--copy", "months=12,years=3,archive"], CLOUD)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/PublicCloud", "/VmAgent"] * 2)
        self.assertEqual([gfs_sent(c) for c in fake.calls],
                         [(5, 12, 1, 1), (0, 12, 1, 1), (5, 12, 2, 2), (0, 12, 2, 2)])
        self.assertEqual(fake.calls[1][1]["blockGenerationDays"], 10)
        self.assertEqual(out.splitlines()[:3], [
            "target=primary year=1 gfs=5w/12m/1y platform=azure vault_tb=37.5",
            f"target=copy1 year=1 gfs=0w/12m/1y {COPY1}",
            "total year=1 vault_tb=61.2 archive_tb=28.9",
        ])

    def test_nas_copy(self):
        rc, out, _, fake = run_cli(["nas", "--tb", "50", "--months", "18", "--forecast-years", "2",
                                    "--copy", "days=60,years=5"], NAS)
        self.assertEqual(rc, 0)
        self.assertEqual([gfs_sent(c) for c in fake.calls],
                         [(0, 12, 0, 1), (0, 0, 1, 1), (0, 18, 0, 2), (0, 0, 2, 2)])
        self.assertEqual(out.splitlines()[3], "target=primary year=2 gfs=0w/18m/0y platform=azure vault_tb=60.8 "
                                              "vault_tb_m1=54.0 gfs_tb=0.0 puts_mo=910/2504")
        self.assertEqual(out.splitlines()[5], "total year=2 vault_tb=121.5")

    def test_hardened_primary_is_local_and_not_in_total(self):
        rc, out, _, _ = run_cli(["vm", "--repo", "hardened", "--tb", "31.9", "--forecast-years", "2",
                                 "--copy", "days=60"], HARDENED)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "target=primary year=1 gfs=0w/0m/0y repo=hardened local_tb=33.4 workspace_tb=10.9")
        self.assertEqual(lines[2], "total year=1 vault_tb=23.0")


class TestYearGroupFormats(unittest.TestCase):
    def test_json_one_entry_per_year(self):
        rc, out, _, _ = run_cli(ISSUE + ["--format", "json"], VM)
        self.assertEqual(rc, 0)
        self.assertEqual(out.count("\n"), 1)
        doc = json.loads(out)
        self.assertEqual([list(e) for e in doc], [["year", "targets", "total"]] * 2)
        self.assertEqual([e["year"] for e in doc], [1, 2])
        self.assertEqual(doc[1]["targets"][1], {
            "target": "copy1", "gfs": "0w/24m/2y", "platform": "azure", "vault_tb": 23.8, "archive_tb": 28.9,
            "immut_overhead_tb": 1.6, "puts_k_mo_perf": [12711, 3122], "puts_k_mo_arch": [2.5, 3.33]})
        self.assertEqual([t["target"] for t in doc[0]["targets"]], ["primary", "copy1"])
        self.assertEqual(doc[0]["total"], {"vault_tb": 46.7, "archive_tb": 28.9})

    def test_dry_run_labels(self):
        rc, out, _, fake = run_cli(ISSUE + ["--dry-run"], VM)
        self.assertEqual((rc, fake.calls), (0, []))
        heads = [" ".join(line.split(" ")[:3]) for line in out.splitlines()]
        self.assertEqual(heads, [
            "target=primary year=1 path=/VmAgent", "target=copy1 year=1 path=/VmAgent",
            "target=primary year=2 path=/VmAgent", "target=copy1 year=2 path=/VmAgent",
        ])
        self.assertEqual(json.loads(out.splitlines()[3].split(" ", 3)[3])["Monthlies"], 24)

    def test_raw_labels(self):
        rc, out, _, _ = run_cli(ISSUE + ["--raw"], VM)
        self.assertEqual(rc, 0)
        self.assertEqual([" ".join(line.split(" ")[:2]) for line in out.splitlines()],
                         ["target=primary year=1", "target=copy1 year=1",
                          "target=primary year=2", "target=copy1 year=2"])


class TestYearGroupChecks(unittest.TestCase):
    def test_copy_problems_reported_once_before_any_request(self):
        rc, out, err, fake = run_cli(["vm", "--tb", "10", "--forecast-years", "3",
                                      "--copy", "days=14,bogus=1"], VM)
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertEqual(len(err.splitlines()), 1)
        self.assertTrue(err.startswith("error: copy1: unknown copy key 'bogus'"), err)
        self.assertIn("days must be >= 30", err)


if __name__ == "__main__":
    unittest.main()
