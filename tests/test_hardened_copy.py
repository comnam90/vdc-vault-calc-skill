"""vm --repo hardened --copy: a hardened repository primary with Vault backup copy jobs (topology A).

Fixtures are live responses: vm_hardened.json is `vm --repo hardened --tb 31.9`,
vm_vault_30d.json is `vm --tb 31.9`, and vm_vault_archive.json is
`vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive`. COPY_ARGS is the
topology A case in the weekly live job.
"""
import json
import unittest

from fake_transport import fixture, run_cli


def by_payload(payload):
    """Answer /VmAgent by request shape: hardened, Vault + archive, or plain Vault."""
    if not payload["ObjectStorage"]:
        return "vm_hardened.json"
    return "vm_vault_archive.json" if payload["archiveTierEnabled"] else "vm_vault_30d.json"


RESPONSES = {"/VmAgent": by_payload}
HARDENED = ["vm", "--repo", "hardened", "--tb", "31.9"]
ARCHIVE_COPY = "weeks=5,months=12,years=3,archive"
COPY_ARGS = HARDENED + ["--copy", ARCHIVE_COPY]
PRIMARY_LINE = "target=primary repo=hardened local_tb=33.4 workspace_tb=10.9"
COPY1_LINE = ("target=copy1 platform=azure vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 "
              "puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33")


class TestHardenedCopyOutput(unittest.TestCase):
    def test_text_primary_copy_and_vault_only_total(self):
        rc, out, err, fake = run_cli(COPY_ARGS, RESPONSES)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out, f"{PRIMARY_LINE}\n{COPY1_LINE}\ntotal vault_tb=23.8 archive_tb=28.9\n")
        self.assertEqual(fake.endpoints, ["/VmAgent", "/VmAgent"])

    def test_total_has_no_archive_when_no_copy_archives(self):
        rc, out, _, _ = run_cli(HARDENED + ["--copy", "days=60"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[-1], "total vault_tb=23.0")

    def test_total_sums_every_vault_copy(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--copy", "days=60"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], PRIMARY_LINE)
        self.assertTrue(lines[2].startswith("target=copy2 platform=azure vault_tb=23.0 "), lines[2])
        # 23.7655 + 22.968 = 46.7335 -> 46.7; the local 33.4 is never added
        self.assertEqual(lines[3], "total vault_tb=46.7 archive_tb=28.9")

    def test_copies_are_unchanged_from_a_vault_primary(self):
        for spec in (ARCHIVE_COPY, "days=60,platform=aws,immut=45"):
            _, vault_out, _, vault = run_cli(["vm", "--tb", "31.9", "--copy", spec], RESPONSES)
            rc, out, _, hardened = run_cli(HARDENED + ["--copy", spec], RESPONSES)
            self.assertEqual(rc, 0, spec)
            self.assertEqual(hardened.calls[1], vault.calls[1], spec)
            self.assertEqual(out.splitlines()[1], vault_out.splitlines()[1], spec)

    def test_json_primary_has_its_line_keys_and_no_platform(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--format", "json"], RESPONSES)
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual(doc["targets"][0], {"target": "primary", "repo": "hardened",
                                             "local_tb": 33.4, "workspace_tb": 10.9})
        self.assertEqual(doc["targets"][1]["target"], "copy1")
        self.assertEqual(doc["targets"][1]["platform"], "azure")
        self.assertEqual(doc["total"], {"vault_tb": 23.8, "archive_tb": 28.9})

    def test_points_local_tier_with_workspace_then_the_copy_tiers(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--points"], RESPONSES)
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], PRIMARY_LINE)
        self.assertEqual(lines[1], "performance(42pts,22.49TB): D1-D7x0.16* D8-D41x0.16 D42x15.95"
                                   " workspace=10.93TB")
        self.assertEqual(lines[2], COPY1_LINE)
        copy_tiers = lines[3:lines.index("total vault_tb=23.8 archive_tb=28.9")]
        self.assertTrue(copy_tiers and all("pts," in t and "workspace" not in t for t in copy_tiers), copy_tiers)
        self.assertTrue(lines[-1].startswith("(D1-D6x0.16"))
        self.assertEqual(sum(line.startswith("(D1-") for line in lines), 1)

    def test_dry_run_labels_each_request(self):
        rc, out, _, fake = run_cli(COPY_ARGS + ["--dry-run"], RESPONSES)
        self.assertEqual((rc, fake.calls), (0, []))
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        for line, name, object_storage in zip(lines, ("primary", "copy1"), (False, True)):
            prefix = f"target={name} path=/VmAgent "
            self.assertTrue(line.startswith(prefix), line)
            self.assertEqual(json.loads(line[len(prefix):])["ObjectStorage"], object_storage)

    def test_raw_labels_each_response(self):
        rc, out, _, _ = run_cli(COPY_ARGS + ["--raw"], RESPONSES)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines(), [
            "target=primary path=/VmAgent " + json.dumps(fixture("vm_hardened.json"), separators=(",", ":")),
            "target=copy1 path=/VmAgent " + json.dumps(fixture("vm_vault_archive.json"), separators=(",", ":")),
        ])


class TestHardenedCopyRules(unittest.TestCase):
    def test_a_copy_spec_has_no_repository_key(self):
        rc, out, err, fake = run_cli(HARDENED + ["--copy", "repo=hardened"], RESPONSES)
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertIn("error: copy1: unknown copy key 'repo'", err)

    def test_each_target_checked_with_its_own_rules(self):
        rc, out, err, fake = run_cli(HARDENED + ["--days", "5", "--copy", "days=20"], RESPONSES)
        self.assertEqual((rc, out, fake.calls), (2, "", []))
        self.assertEqual(err, "error: primary: --days (5) must be >= --immut (7): VBR keeps locked backups "
                              "past retention, which the calculator doesn't size\n"
                              "error: copy1: days must be >= 30 for Vault; days (20) must be >= immut (30)\n")

    def test_primary_platform_and_archive_still_rejected(self):
        rc, _, err, fake = run_cli(HARDENED + ["--platform", "aws", "--archive", "--copy", ARCHIVE_COPY],
                                   RESPONSES)
        self.assertEqual((rc, fake.calls), (2, []))
        self.assertIn("error: primary: --platform has no effect on a hardened repository", err)
        self.assertIn("--archive: Vault Archive needs a Vault tier in front of it", err)


if __name__ == "__main__":
    unittest.main()
