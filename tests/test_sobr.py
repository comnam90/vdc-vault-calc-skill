"""vm --repo hardened --capacity: a SOBR with a hardened repository performance tier
and a Vault capacity tier (topology B, no archive).

Fixtures are live responses to 31.9 TiB, 30 days, 5W/12M/3Y with --capacity-immut 30:
vm_sobr_copy[_aws].json is `--capacity copy`, and vm_sobr_move[_aws].json and
vm_sobr_both[_aws].json are `--capacity move|both --immut 14 --move-days 14`
(a window equal to the lock). `_aws` is block generation 30, the rest 10.
vm_sobr_{move,copy}_archive.json add `--archive` to `--capacity move|copy` at the
defaults (--immut 7, --move-days 14, archive window 90).
"""
import json
import unittest

from fake_transport import fixture, run_cli


def by_payload(payload):
    """Answer /VmAgent by request shape: SOBR policy and platform, or plain Vault."""
    if payload["ObjectStorage"]:
        return "vm_vault_archive.json" if payload["archiveTierEnabled"] else "vm_vault_30d.json"
    if not (payload["copyCapacityTierEnabled"] or payload["moveCapacityTierEnabled"]):
        return "vm_hardened.json"
    policy = {(True, False): "copy", (False, True): "move", (True, True): "both"}[
        (payload["copyCapacityTierEnabled"], payload["moveCapacityTierEnabled"])]
    if payload["archiveTierEnabled"]:
        return f"vm_sobr_{policy}_archive.json"
    return f"vm_sobr_{policy}{'_aws' if payload['blockGenerationDays'] == 30 else ''}.json"


RESPONSES = {"/VmAgent": by_payload}
NO_GFS = ["vm", "--repo", "hardened", "--tb", "31.9"]
HARDENED = NO_GFS + ["--weeks", "5", "--months", "12", "--years", "3"]
COPY = HARDENED + ["--capacity", "copy"]
MOVE = HARDENED + ["--capacity", "move", "--immut", "14"]
BOTH = HARDENED + ["--capacity", "both", "--immut", "14"]
LINES = {
    "copy": "repo=hardened capacity=copy platform=azure local_tb=47.9 workspace_tb=10.9 vault_tb=43.4 "
            "immut_overhead_tb=6.4",
    "move": "repo=hardened capacity=move platform=azure local_tb=29.0 workspace_tb=10.9 vault_tb=41.2 "
            "immut_overhead_tb=6.4",
    "both": "repo=hardened capacity=both platform=azure local_tb=29.0 workspace_tb=10.9 vault_tb=43.4 "
            "immut_overhead_tb=6.4",
}
AWS_LINES = {
    "copy": "repo=hardened capacity=copy platform=aws local_tb=47.9 workspace_tb=10.9 vault_tb=46.6 "
            "immut_overhead_tb=9.6",
    "move": "repo=hardened capacity=move platform=aws local_tb=29.0 workspace_tb=10.9 vault_tb=44.3 "
            "immut_overhead_tb=9.6",
    "both": "repo=hardened capacity=both platform=aws local_tb=29.0 workspace_tb=10.9 vault_tb=46.6 "
            "immut_overhead_tb=9.6",
}
ARGS = {"copy": COPY, "move": MOVE, "both": BOTH}


class TestSobrRequest(unittest.TestCase):
    def changed(self, argv):
        """The payload fields that differ from a hardened repository on its own."""
        _, _, _, local = run_cli(HARDENED, RESPONSES)
        rc, _, err, fake = run_cli(argv, RESPONSES)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/VmAgent"])
        sent, alone = fake.calls[0][1], local.calls[0][1]
        self.assertEqual(sent.keys(), alone.keys())
        return {k: v for k, v in sent.items() if alone.get(k) != v}

    def test_copy_turns_on_the_copy_policy_and_the_vault_capacity_tier(self):
        self.assertEqual(self.changed(COPY), {
            "copyCapacityTierEnabled": True, "isCapTierVDCV": True, "immutableCapDays": 30,
        })

    def test_move_and_both_send_the_window(self):
        common = {"isCapTierVDCV": True, "capacityTierDays": 21, "immutableCapDays": 30,
                  "immutablePerfDays": 14}
        self.assertEqual(self.changed(MOVE + ["--move-days", "21"]),
                         {**common, "moveCapacityTierEnabled": True})
        self.assertEqual(self.changed(BOTH + ["--move-days", "21"]),
                         {**common, "moveCapacityTierEnabled": True, "copyCapacityTierEnabled": True})

    def test_capacity_immutability_is_sent_on_the_capacity_tier(self):
        _, _, _, fake = run_cli(COPY + ["--capacity-immut", "45", "--days", "45"], RESPONSES)
        sent = fake.calls[0][1]
        self.assertEqual((sent["immutableCap"], sent["immutableCapDays"], sent["immutablePerfDays"]),
                         (True, 45, 7))

    def test_platform_sets_the_capacity_tier_block_generation(self):
        for platform, days in (("azure", 10), ("aws", 30)):
            _, _, _, fake = run_cli(COPY + ["--platform", platform], RESPONSES)
            self.assertEqual(fake.calls[0][1]["blockGenerationDays"], days, platform)
        _, _, _, fake = run_cli(COPY, RESPONSES)
        self.assertEqual(fake.calls[0][1]["blockGenerationDays"], 10)


class TestSobrOutput(unittest.TestCase):
    def test_text_is_one_line_per_policy_and_platform(self):
        for policy, argv in ARGS.items():
            rc, out, err, _ = run_cli(argv, RESPONSES)
            self.assertEqual((rc, out, err), (0, LINES[policy] + "\n", ""), policy)
            rc, out, err, _ = run_cli(argv + ["--platform", "aws"], RESPONSES)
            self.assertEqual((rc, out, err), (0, AWS_LINES[policy] + "\n", ""), policy)

    def test_no_capacity_tier_puts(self):
        _, out, _, _ = run_cli(COPY, RESPONSES)
        self.assertNotIn("puts", out)

    def test_json_uses_the_same_keys(self):
        rc, out, _, _ = run_cli(MOVE + ["--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), {
            "repo": "hardened", "capacity": "move", "platform": "azure", "local_tb": 29.0,
            "workspace_tb": 10.9, "vault_tb": 41.2, "immut_overhead_tb": 6.4})

    def test_points_print_the_performance_tier_then_the_capacity_tier(self):
        rc, out, _, _ = run_cli(MOVE + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], LINES["move"])
        self.assertEqual(lines[1], "performance(14pts,18.02TB): D1-D6x0.16* W1x0.16* D8-D13x0.16* W2x15.95*"
                                   " workspace=10.93TB")
        self.assertTrue(lines[2].startswith("capacity(41pts,34.81TB): D15-D20x0.16* W3x0.16* "), lines[2])
        self.assertTrue(lines[3].startswith("(D1-D6x0.16"))
        self.assertEqual(len(lines), 4)

    def test_points_keep_tier_order_when_the_capacity_tier_starts_first(self):
        # In copy mode both tiers hold day 1, and the capacity tier's comes first in the response.
        rc, out, _, _ = run_cli(COPY + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertTrue(lines[1].startswith("performance(55pts,37.0TB): "), lines[1])
        self.assertTrue(lines[1].endswith(" workspace=10.93TB"), lines[1])
        self.assertTrue(lines[2].startswith("capacity(55pts,37.05TB): "), lines[2])
        self.assertNotIn("workspace", lines[2])

    def test_a_point_with_empty_flags_prints_as_a_mutable_daily(self):
        # The live copy response has a capacity point at day 7 with flags "".
        rc, out, _, _ = run_cli(COPY + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        capacity = out.splitlines()[2]
        self.assertNotIn("?", capacity)
        self.assertIn(" D1-D6x0.16* D7x0.16 D8-D13x0.16* ", capacity)

    def test_dry_run_prints_the_request_unlabelled(self):
        rc, out, _, fake = run_cli(BOTH + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, fake.calls), (0, []))
        sent = json.loads(out)
        self.assertEqual((sent["copyCapacityTierEnabled"], sent["moveCapacityTierEnabled"]), (True, True))

    def test_raw_prints_the_response(self):
        rc, out, _, _ = run_cli(BOTH + ["--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), fixture("vm_sobr_both.json"))


class TestSobrWithCopies(unittest.TestCase):
    def test_the_sobr_is_the_primary_and_total_adds_the_capacity_tier(self):
        rc, out, err, fake = run_cli(COPY + ["--copy", "days=60"], RESPONSES)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/VmAgent", "/VmAgent"])
        lines = out.splitlines()
        self.assertEqual(lines[0], "target=primary " + LINES["copy"])
        self.assertTrue(lines[1].startswith("target=copy1 platform=azure vault_tb=23.0 "), lines[1])
        # 43.384 + 22.968 = 66.352 -> 66.4; the local 47.9 is never added
        self.assertEqual(lines[2], "total vault_tb=66.4")
        self.assertEqual(len(lines), 3)

    def test_platform_is_not_repeated_on_the_primary(self):
        _, out, _, _ = run_cli(COPY + ["--platform", "aws", "--copy", "days=60"], RESPONSES)
        self.assertEqual(out.splitlines()[0], "target=primary " + AWS_LINES["copy"])

    def test_json_primary_has_the_line_keys(self):
        rc, out, _, _ = run_cli(COPY + ["--copy", "days=60", "--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual(doc["targets"][0], {
            "target": "primary", "repo": "hardened", "capacity": "copy", "platform": "azure",
            "local_tb": 47.9, "workspace_tb": 10.9, "vault_tb": 43.4, "immut_overhead_tb": 6.4})
        self.assertEqual(doc["total"], {"vault_tb": 66.4})


ARCHIVE_LINES = {
    "move": LINES["move"].replace("vault_tb=41.2", "vault_tb=27.4") + " archive_tb=28.9 puts_k_mo_arch=2.5/3.33",
    "copy": LINES["copy"].replace("vault_tb=43.4", "vault_tb=29.7") + " archive_tb=28.9 puts_k_mo_arch=2.5/3.33",
}
MOVE_ARCHIVE = HARDENED + ["--capacity", "move", "--archive"]
COPY_ARCHIVE = COPY + ["--archive"]


class TestSobrArchive(unittest.TestCase):
    def test_the_sobr_line_adds_the_archive_tier(self):
        for policy, argv in (("move", MOVE_ARCHIVE), ("copy", COPY_ARCHIVE)):
            rc, out, err, fake = run_cli(argv, RESPONSES)
            self.assertEqual((rc, out, err), (0, ARCHIVE_LINES[policy] + "\n", ""), policy)
            self.assertEqual(fake.endpoints, ["/VmAgent"])

    def test_archive_is_sent_with_the_capacity_tier_immutability(self):
        _, _, _, plain = run_cli(HARDENED + ["--capacity", "move"], RESPONSES)
        rc, _, _, fake = run_cli(MOVE_ARCHIVE + ["--archive-days", "120", "--archive-immut", "365"], RESPONSES)
        self.assertEqual(rc, 0)
        sent, alone = fake.calls[0][1], plain.calls[0][1]
        self.assertEqual({k: v for k, v in sent.items() if alone[k] != v},
                         {"archiveTierEnabled": True, "archiveTierDays": 120})
        self.assertEqual((sent["immutableCap"], sent["immutableCapDays"]), (True, 30))

    def test_archive_immutability_never_replaces_the_capacity_immutability(self):
        _, _, _, fake = run_cli(COPY_ARCHIVE + ["--capacity-immut", "60", "--days", "60",
                                                "--archive-immut", "200"], RESPONSES)
        self.assertEqual(fake.calls[0][1]["immutableCapDays"], 60)

    def test_standalone_archives_are_sent(self):
        rc, _, _, fake = run_cli(MOVE_ARCHIVE + ["--standalone"], RESPONSES)
        self.assertEqual(rc, 0)
        sent = fake.calls[0][1]
        self.assertEqual((sent["archiveTierEnabled"], sent["archiveTierStandalone"]), (True, True))

    def test_json_adds_the_archive_keys(self):
        rc, out, _, _ = run_cli(MOVE_ARCHIVE + ["--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), {
            "repo": "hardened", "capacity": "move", "platform": "azure", "local_tb": 29.0,
            "workspace_tb": 10.9, "vault_tb": 27.4, "immut_overhead_tb": 6.4,
            "archive_tb": 28.9, "puts_k_mo_arch": [2.5, 3.33]})

    def test_points_add_an_archive_line_after_the_capacity_line(self):
        rc, out, _, _ = run_cli(MOVE_ARCHIVE + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], ARCHIVE_LINES["move"])
        self.assertTrue(lines[1].startswith("performance(14pts,"), lines[1])
        self.assertTrue(lines[1].endswith(" workspace=10.93TB"), lines[1])
        self.assertTrue(lines[2].startswith("capacity(29pts,"), lines[2])
        self.assertTrue(lines[3].startswith("archive(12pts,"), lines[3])
        self.assertTrue(lines[4].startswith("(D1-D6x0.16"))
        self.assertEqual(len(lines), 5)

    def test_with_copies_total_sums_every_archive(self):
        responses = {"/VmAgent": lambda p: "vm_vault_archive.json" if p["ObjectStorage"] else by_payload(p)}
        rc, out, err, fake = run_cli(MOVE_ARCHIVE + ["--copy", "weeks=5,months=12,years=3,archive"], responses)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.endpoints, ["/VmAgent", "/VmAgent"])
        lines = out.splitlines()
        self.assertEqual(lines[0], "target=primary " + ARCHIVE_LINES["move"])
        self.assertTrue(lines[1].startswith("target=copy1 platform=azure vault_tb=23.8 archive_tb=28.9 "), lines[1])
        # vault 27.434 + 23.766 = 51.2; archive 28.8695 + 28.8695 = 57.7; local 29.0 never added
        self.assertEqual(lines[2], "total vault_tb=51.2 archive_tb=57.7")
        self.assertEqual(len(lines), 3)


class TestSobrRules(unittest.TestCase):
    def rejected(self, argv):
        rc, out, err, fake = run_cli(argv, RESPONSES)
        self.assertEqual((rc, out, fake.calls), (2, "", []), argv)
        return err

    def test_capacity_needs_a_hardened_repository(self):
        for argv in (["vm", "--tb", "31.9", "--capacity", "copy"],
                     ["vm", "--repo", "vault", "--tb", "31.9", "--capacity", "move"]):
            self.assertIn("--capacity needs --repo hardened", self.rejected(argv))

    def test_capacity_options_need_capacity(self):
        for flag in (["--move-days", "14"], ["--capacity-immut", "30"]):
            self.assertIn(f"{flag[0]} needs --capacity", self.rejected(HARDENED + flag), flag)
            self.assertIn(f"{flag[0]} needs --capacity", self.rejected(["vm", "--tb", "31.9"] + flag), flag)

    def test_move_days_needs_a_move_policy(self):
        self.assertIn("--move-days needs --capacity move or both",
                      self.rejected(COPY + ["--move-days", "14"]))

    def test_move_days_must_not_be_negative(self):
        self.assertIn("--move-days must be >= 0", self.rejected(MOVE + ["--move-days", "-1"]))

    def test_a_window_shorter_than_the_lock_is_not_sized_yet(self):
        err = self.rejected(MOVE + ["--immut", "30"])
        self.assertIn("--move-days (14, the default) must be >= --immut (30)", err)
        err = self.rejected(MOVE + ["--immut", "30", "--move-days", "21"])
        self.assertIn("--move-days (21) must be >= --immut (30)", err)

    def test_a_window_equal_to_the_lock_is_sized(self):
        rc, _, _, fake = run_cli(MOVE + ["--move-days", "14"], RESPONSES)
        self.assertEqual((rc, fake.calls[0][1]["capacityTierDays"]), (0, 14))

    def test_capacity_immutability_range_is_30_to_999(self):
        for immut in ("29", "1000"):
            self.assertIn("--capacity-immut must be 30-999 days",
                          self.rejected(COPY + ["--capacity-immut", immut, "--days", "2000"]))
        for immut in ("30", "999"):
            rc, _, _, _ = run_cli(COPY + ["--capacity-immut", immut, "--days", "999"], RESPONSES)
            self.assertEqual(rc, 0, immut)

    def test_vault_retention_rules_apply(self):
        self.assertIn("--days must be >= 30 for Vault", self.rejected(COPY + ["--days", "20"]))
        self.assertIn("--days (40) must be >= --capacity-immut (60)",
                      self.rejected(COPY + ["--days", "40", "--capacity-immut", "60"]))

    def test_hardened_rules_still_apply(self):
        self.assertIn("--immut must be 7-9999 days on a hardened repository",
                      self.rejected(COPY + ["--immut", "6"]))
        self.assertIn("--days (30) must be >= --immut (45)", self.rejected(COPY + ["--immut", "45"]))
        self.assertIn("--change must be >= 0.1", self.rejected(COPY + ["--change", "0.05"]))

    def test_platform_still_rejected_without_capacity(self):
        self.assertIn("--platform has no effect on a hardened repository",
                      self.rejected(HARDENED + ["--platform", "aws"]))

    def test_archive_needs_an_azure_capacity_tier(self):
        err = self.rejected(MOVE_ARCHIVE + ["--platform", "aws"])
        self.assertEqual(err, "error: Vault Archive needs an Azure-edition Vault capacity tier (--platform azure)\n")

    def test_archive_rules_apply_behind_a_capacity_tier(self):
        err = self.rejected(NO_GFS + ["--months", "3", "--capacity", "move", "--archive",
                                             "--archive-days", "89", "--archive-immut", "179"])
        self.assertEqual(err, "error: --archive-days must be >= 90 for Vault Archive; "
                              "--archive-immut must be >= 180 days (Vault Archive minimum); "
                              "Vault Archive needs --weeks>=26 or --months>=6 or --years>=1\n")

    def test_archive_at_the_rule_minimums_is_sized(self):
        for gfs in (["--weeks", "26"], ["--months", "6"], ["--years", "1"]):
            rc, _, err, _ = run_cli(NO_GFS + gfs + ["--capacity", "copy", "--archive"], RESPONSES)
            self.assertEqual((rc, err), (0, ""), gfs)

    def test_every_problem_in_one_error(self):
        err = self.rejected(MOVE + ["--days", "20", "--capacity-immut", "25", "--move-days", "7"])
        self.assertEqual(err.count("error: "), 1)
        self.assertEqual(err, "error: --capacity-immut must be 30-999 days (Vault capacity tier); "
                              "--days must be >= 30 for Vault; --days (20) must be >= --capacity-immut (25); "
                              "--move-days (7) must be >= --immut (14): a window shorter than the "
                              "hardened lock isn't sized yet\n")


if __name__ == "__main__":
    unittest.main()
