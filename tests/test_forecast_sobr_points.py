"""--forecast-years N with a SOBR primary (--capacity) and with --points.

A SOBR is sized once per year like any other target; a split SOBR (--move-days
< --immut) still sends its local and real-window requests each year, prints one
line per year and warns once. --points prints the final year's restore points
only. The points tests answer the final year with a different fixture from the
earlier years, so they fail if an earlier year's points are printed.
"""
import json
import unittest

from fake_transport import run_cli
from test_sobr_split import ARCHIVE_LINE, LINE, RESPONSES, SPLIT, WARNING, by_window, windows

FORECAST = ["--growth", "10", "--forecast-years", "2"]
SOBR_YEAR = SPLIT + FORECAST


def final_year(n, final, earlier):
    """A responder that answers the final sizing period year n with one fixture, earlier years with another."""
    return lambda p: final if p["GrowthRateScopeYears"] == n else earlier


def tier_lines(lines):
    """The --points lines among output lines: everything but target, year, total and plain figure lines."""
    return [line for line in lines if line.split("(", 1)[0] in ("performance", "capacity", "archive")
            or line.startswith("(D1-")]


class TestSobrPerYear(unittest.TestCase):
    def test_split_each_year_one_line_per_year_one_warning(self):
        rc, out, err, fake = run_cli(SOBR_YEAR, RESPONSES)
        self.assertEqual((rc, err), (0, WARNING))
        self.assertEqual(out.splitlines(), [f"year=1 gfs=5w/12m/1y {LINE}", f"year=2 gfs=5w/12m/2y {LINE}"])
        self.assertEqual(windows(fake), [14, 30, 14, 30])
        self.assertEqual([p["GrowthRateScopeYears"] for _, p in fake.calls], [1, 1, 2, 2])
        self.assertEqual([p["Yearlies"] for _, p in fake.calls], [1, 1, 2, 2])

    def test_archive_goes_only_on_each_years_real_window_request(self):
        rc, out, err, fake = run_cli(SOBR_YEAR + ["--archive"], RESPONSES)
        self.assertEqual((rc, err), (0, WARNING))
        self.assertEqual(out.splitlines()[1], f"year=2 gfs=5w/12m/2y {ARCHIVE_LINE}")
        self.assertEqual([(p["capacityTierDays"], p["archiveTierEnabled"]) for _, p in fake.calls],
                         [(14, True), (30, False)] * 2)

    def test_unsplit_sobr_is_one_request_per_year(self):
        argv = [x if x != "move" else "copy" for x in SPLIT] + FORECAST
        rc, out, err, fake = run_cli(argv, {"/VmAgent": "vm_sobr_copy.json"})
        self.assertEqual((rc, err, len(fake.calls)), (0, "", 2))
        self.assertTrue(out.splitlines()[1].startswith("year=2 gfs=5w/12m/2y repo=hardened capacity=copy "))

    def test_dry_run_labels_year_then_tier(self):
        rc, out, err, fake = run_cli(SOBR_YEAR + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, err, fake.calls), (0, WARNING, []))
        self.assertEqual([" ".join(line.split(" ", 2)[:2]) for line in out.splitlines()], [
            "year=1 tier=capacity", "year=1 tier=performance", "year=2 tier=capacity", "year=2 tier=performance"])

    def test_with_copies_total_is_vault_only_and_one_warning(self):
        responses = {"/VmAgent": lambda p: "vm_vault_30d.json" if p["ObjectStorage"] else by_window(p)}
        rc, out, err, fake = run_cli(SOBR_YEAR + ["--copy", "years=7"], responses)
        self.assertEqual((rc, err), (0, WARNING))
        self.assertEqual(len(fake.calls), 6)
        lines = out.splitlines()
        self.assertEqual(lines[0], f"target=primary year=1 gfs=5w/12m/1y {LINE}")
        self.assertTrue(lines[1].startswith("target=copy1 year=1 gfs=0w/0m/1y platform=azure vault_tb=23.0"))
        self.assertEqual(lines[2], "total year=1 vault_tb=64.1")  # SOBR vault_tb + copy, unrounded; never local_tb
        self.assertEqual(lines[5], "total year=2 vault_tb=64.1")
        self.assertEqual(len(lines), 6)

    def test_with_copies_dry_run_labels(self):
        rc, out, _, _ = run_cli(SOBR_YEAR + ["--copy", "years=7", "--dry-run"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual([line.split(" {", 1)[0] for line in out.splitlines()][:3], [
            "target=primary year=1 tier=capacity path=/VmAgent",
            "target=primary year=1 tier=performance path=/VmAgent",
            "target=copy1 year=1 path=/VmAgent"])

    def test_sobr_points_final_year_only(self):
        rc, out, err, _ = run_cli(SOBR_YEAR + ["--archive", "--points"], RESPONSES)
        _, today, _, _ = run_cli(SPLIT + ["--archive", "--points"], RESPONSES)
        self.assertEqual((rc, err), (0, WARNING))
        lines = out.splitlines()
        self.assertEqual(lines[:2], [f"year=1 gfs=5w/12m/1y {ARCHIVE_LINE}", f"year=2 gfs=5w/12m/2y {ARCHIVE_LINE}"])
        self.assertEqual(lines[2:], today.splitlines()[1:])


class TestPointsFinalYear(unittest.TestCase):
    VM = ["vm", "--tb", "10", "--forecast-years", "3", "--points"]
    VM_RESPONSES = {"/VmAgent": final_year(3, "vm_vault_archive.json", "vm_vault_30d.json")}

    def test_vm_points_block_once_after_the_final_year(self):
        rc, out, err, _ = run_cli(self.VM, self.VM_RESPONSES)
        _, today, _, _ = run_cli(["vm", "--tb", "10", "--points"], {"/VmAgent": "vm_vault_archive.json"})
        self.assertEqual((rc, err), (0, ""))
        lines = out.splitlines()
        self.assertEqual([line.split(" ", 1)[0] for line in lines[:3]], ["year=1", "year=2", "year=3"])
        self.assertEqual(lines[3:], today.splitlines()[1:])

    def test_vm_json_points_only_on_the_final_row(self):
        rc, out, _, _ = run_cli(self.VM + ["--format", "json"], self.VM_RESPONSES)
        _, today, _, _ = run_cli(["vm", "--tb", "10", "--points", "--format", "json"],
                                 {"/VmAgent": "vm_vault_archive.json"})
        self.assertEqual(rc, 0)
        rows = json.loads(out)
        self.assertEqual(["points" in r for r in rows], [False, False, True])
        self.assertEqual(rows[2]["points"], json.loads(today)["points"])

    def test_cloud_points_request_each_year_points_for_the_final_year(self):
        responses = {"/PublicCloud": "cloud_azure.json",
                     "/VmAgent": final_year(3, "cloud_points_azure.json", "vm_vault_30d.json")}
        argv = ["cloud", "--platform", "azure", "--tb", "31.9", "--weeks", "5", "--months", "12",
                "--years", "3", "--forecast-years", "3", "--points"]
        rc, out, err, fake = run_cli(argv, responses)
        _, today, _, _ = run_cli(argv[:-3] + ["--points"],
                                 {"/PublicCloud": "cloud_azure.json", "/VmAgent": "cloud_points_azure.json"})
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/PublicCloud", "/VmAgent"] * 3)
        self.assertEqual([p["Yearlies"] for path, p in fake.calls if path == "/VmAgent"], [1, 2, 3])
        lines = out.splitlines()
        # Earlier years answer the points request with a smaller VM figure, so their lines drift.
        self.assertTrue(lines[0].startswith("year=1 gfs=5w/12m/1y vault_tb=37.5 platform=azure points_drift_tb="))
        self.assertEqual(lines[2], "year=3 gfs=5w/12m/3y " + today.splitlines()[0])
        self.assertEqual(lines[3:], today.splitlines()[1:])

    def test_with_copies_points_follow_each_final_year_target(self):
        argv = ["vm", "--tb", "10", "--forecast-years", "2", "--points", "--copy", "days=60"]
        rc, out, err, _ = run_cli(argv, {"/VmAgent": final_year(2, "vm_vault_archive.json", "vm_vault_30d.json")})
        _, today, _, _ = run_cli(["vm", "--tb", "10", "--points", "--copy", "days=60"],
                                 {"/VmAgent": "vm_vault_archive.json"})
        self.assertEqual((rc, err), (0, ""))
        lines = out.splitlines()
        self.assertEqual([line.split(" ", 2)[:2] for line in lines[:3]],
                         [["target=primary", "year=1"], ["target=copy1", "year=1"], ["total", "year=1"]])
        year2, plain = lines[3:], today.splitlines()
        # Same layout as --copy --points today: each target's tier lines after it, total, then the legend.
        self.assertEqual([line.split(" ", 1)[0] for line in year2],
                         [line.split(" ", 1)[0] for line in plain])
        self.assertEqual(tier_lines(year2), tier_lines(plain))
        self.assertTrue(year2[-2].startswith("total year=2 "), year2[-2])

    def test_with_copies_json_points_only_in_the_final_year(self):
        argv = ["vm", "--tb", "10", "--forecast-years", "2", "--points", "--copy", "days=60", "--format", "json"]
        rc, out, _, _ = run_cli(argv, {"/VmAgent": final_year(2, "vm_vault_archive.json", "vm_vault_30d.json")})
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual([["points" in t for t in e["targets"]] for e in doc], [[False, False], [True, True]])

    def test_nas_points_still_rejected_once(self):
        rc, out, err, fake = run_cli(["nas", "--tb", "10", "--forecast-years", "3", "--points"])
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertEqual(err, "error: --points is only supported for vm\n")


if __name__ == "__main__":
    unittest.main()
