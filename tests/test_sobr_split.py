"""A SOBR whose move window is shorter than the hardened lock (--move-days < --immut).

VBR keeps locked backups on the hardened repository until their lock expires,
so the local tier is sized by a second request with window max(move-days, immut)
and the Vault capacity tier (and archive) by a request with the real window.

Fixtures are live responses to `vm --repo hardened --tb 31.9 --weeks 5 --months 12
--years 3 --capacity move --immut 30`: vm_sobr_split_window.json is the real
14-day window, vm_sobr_split_window_archive.json the same with --archive, and
vm_sobr_split_local.json the local request (capacityTierDays 30, no archive).
"""
import json
import unittest

from fake_transport import fixture, run_cli
from test_sobr import by_payload


def by_window(payload):
    """Answer the split's requests by the window sent; anything else as test_sobr does."""
    if payload["ObjectStorage"] or payload["immutablePerfDays"] != 30 or not payload["moveCapacityTierEnabled"]:
        return by_payload(payload)
    if payload["capacityTierDays"] == 30:
        assert not payload["archiveTierEnabled"], "the local request must not send the archive"
        return "vm_sobr_split_local.json"
    assert payload["capacityTierDays"] == 14, payload["capacityTierDays"]
    return "vm_sobr_split_window_archive.json" if payload["archiveTierEnabled"] else "vm_sobr_split_window.json"


RESPONSES = {"/VmAgent": by_window}
SPLIT = ["vm", "--repo", "hardened", "--tb", "31.9", "--weeks", "5", "--months", "12", "--years", "3",
         "--capacity", "move", "--immut", "30"]
LINE = ("repo=hardened capacity=move platform=azure local_tb=32.3 workspace_tb=10.9 vault_tb=41.2 "
        "immut_overhead_tb=6.4")
ARCHIVE_LINE = ("repo=hardened capacity=move platform=azure local_tb=32.3 workspace_tb=10.9 vault_tb=27.4 "
                "immut_overhead_tb=6.4 archive_tb=28.9 puts_k_mo_arch=2.5/3.33")
WARNING = ("warning: primary: --immut (30) > --move-days (14): locked backups stay on the hardened "
           "repository until their lock expires; local_tb sized with a 30-day window\n")


def windows(fake):
    return [p["capacityTierDays"] for _, p in fake.calls]


class TestSplitRequests(unittest.TestCase):
    def test_two_requests_one_line_and_a_warning(self):
        rc, out, err, fake = run_cli(SPLIT, RESPONSES)
        self.assertEqual((rc, out, err), (0, LINE + "\n", WARNING))
        self.assertEqual(fake.endpoints, ["/VmAgent", "/VmAgent"])
        self.assertEqual(sorted(windows(fake)), [14, 30])

    def test_the_requests_differ_only_in_the_window(self):
        _, _, _, fake = run_cli(SPLIT, RESPONSES)
        (_, a), (_, b) = fake.calls
        self.assertEqual({k for k in a if a[k] != b[k]}, {"capacityTierDays"})

    def test_archive_goes_only_on_the_real_window_request(self):
        rc, out, err, fake = run_cli(SPLIT + ["--archive"], RESPONSES)
        self.assertEqual((rc, out, err), (0, ARCHIVE_LINE + "\n", WARNING))
        sent = {p["capacityTierDays"]: p for _, p in fake.calls}
        self.assertEqual((sent[14]["archiveTierEnabled"], sent[30]["archiveTierEnabled"]), (True, False))
        self.assertEqual({k for k in sent[14] if sent[14][k] != sent[30][k]},
                         {"capacityTierDays", "archiveTierEnabled"})

    def test_a_window_equal_to_the_lock_is_one_request(self):
        rc, _, err, fake = run_cli(SPLIT + ["--move-days", "30"], {"/VmAgent": "vm_sobr_split_local.json"})
        self.assertEqual((rc, err, windows(fake)), (0, "", [30]))

    def test_one_day_short_of_the_lock_splits(self):
        rc, _, err, fake = run_cli(SPLIT + ["--move-days", "29"], {"/VmAgent": "vm_sobr_split_window.json"})
        self.assertEqual((rc, sorted(windows(fake))), (0, [29, 30]))
        self.assertIn("--immut (30) > --move-days (29)", err)

    def test_a_zero_window_splits_with_the_lock_as_the_local_window(self):
        rc, _, err, fake = run_cli(SPLIT + ["--move-days", "0"], {"/VmAgent": "vm_sobr_split_window.json"})
        self.assertEqual((rc, sorted(windows(fake))), (0, [0, 30]))
        self.assertIn("local_tb sized with a 30-day window", err)

    def test_the_article_fits_the_window(self):
        argv = SPLIT[:-1] + ["8", "--move-days", "7", "--days", "30"]
        _, _, err, _ = run_cli(argv, {"/VmAgent": "vm_sobr_split_window.json"})
        self.assertTrue(err.endswith("local_tb sized with an 8-day window\n"), err)

    def test_no_warning_when_a_request_fails(self):
        rc, out, err, _ = run_cli(SPLIT, {"/VmAgent": RuntimeError("HTTP 500: boom")})
        self.assertEqual((rc, out, err), (3, "", "error: HTTP 500: boom\n"))

    def test_both_policy_splits_too(self):
        argv = [x if x != "move" else "both" for x in SPLIT]
        rc, _, err, fake = run_cli(argv, {"/VmAgent": "vm_sobr_split_window.json"})
        self.assertEqual((rc, sorted(windows(fake))), (0, [14, 30]))
        self.assertEqual(err, WARNING)

    def test_a_copy_policy_never_splits(self):
        argv = [x if x != "move" else "copy" for x in SPLIT]
        rc, _, err, fake = run_cli(argv, {"/VmAgent": "vm_sobr_copy.json"})
        self.assertEqual((rc, err, len(fake.calls)), (0, "", 1))


class TestSplitOutput(unittest.TestCase):
    def test_json_is_unchanged_in_shape_and_stderr_has_the_warning(self):
        rc, out, err, _ = run_cli(SPLIT + ["--format", "json"], RESPONSES)
        self.assertEqual((rc, err), (0, WARNING))
        self.assertEqual(json.loads(out), {
            "repo": "hardened", "capacity": "move", "platform": "azure", "local_tb": 32.3,
            "workspace_tb": 10.9, "vault_tb": 41.2, "immut_overhead_tb": 6.4})

    def test_points_take_each_tier_from_the_request_that_sized_it(self):
        rc, out, _, _ = run_cli(SPLIT + ["--archive", "--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        local = [p for p in fixture("vm_sobr_split_local.json")["data"]["restorePoints"]
                 if p["pointType"] == "performanceTier"]
        window = fixture("vm_sobr_split_window_archive.json")["data"]["restorePoints"]
        n = {t: sum(p["pointType"] == f"{t}Tier" for p in window) for t in ("capacity", "archive")}
        self.assertTrue(lines[1].startswith(f"performance({len(local)}pts,"), lines[1])
        self.assertTrue(lines[1].endswith(" workspace=10.93TB"), lines[1])
        self.assertTrue(lines[2].startswith(f"capacity({n['capacity']}pts,"), lines[2])
        self.assertTrue(lines[3].startswith(f"archive({n['archive']}pts,"), lines[3])
        self.assertEqual(len(lines), 5)

    def test_dry_run_prints_both_requests_labelled_by_tier(self):
        rc, out, err, fake = run_cli(SPLIT + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, err, fake.calls), (0, WARNING, []))
        lines = out.splitlines()
        self.assertEqual([l.split(" ", 1)[0] for l in lines], ["tier=capacity", "tier=performance"])
        self.assertEqual([json.loads(l.split(" ", 1)[1])["capacityTierDays"] for l in lines], [14, 30])

    def test_raw_prints_both_responses_labelled_by_tier(self):
        rc, out, _, _ = run_cli(SPLIT + ["--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines, ["tier=capacity " + json.dumps(fixture("vm_sobr_split_window.json"),
                                                               separators=(",", ":")),
                                 "tier=performance " + json.dumps(fixture("vm_sobr_split_local.json"),
                                                                  separators=(",", ":"))])

    def test_with_copies_the_labels_follow_the_target(self):
        rc, out, err, fake = run_cli(SPLIT + ["--copy", "days=60", "--dry-run"], RESPONSES)
        self.assertEqual((rc, err), (0, WARNING))
        self.assertEqual([l.split(" {", 1)[0] for l in out.splitlines()], [
            "target=primary tier=capacity path=/VmAgent",
            "target=primary tier=performance path=/VmAgent",
            "target=copy1 path=/VmAgent"])

    def test_with_copies_the_total_adds_the_real_window_capacity_tier(self):
        responses = {"/VmAgent": lambda p: "vm_vault_30d.json" if p["ObjectStorage"] else by_window(p)}
        rc, out, err, _ = run_cli(SPLIT + ["--copy", "days=60"], responses)
        self.assertEqual((rc, err), (0, WARNING))
        lines = out.splitlines()
        self.assertEqual(lines[0], "target=primary " + LINE)
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[2].startswith("total vault_tb="), lines[2])
        self.assertNotIn("local", lines[2])


if __name__ == "__main__":
    unittest.main()
