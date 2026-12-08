"""Every numeric flag has a floor the CLI checks before any request.

BOUNDS names, per workload, a value just below each numeric flag's floor and the
floor itself. Below it: exit 2, no request, and the error names the flag. At it:
the flag raises no error. A numeric flag missing from BOUNDS fails, so a new flag
(or a lifted rule that quietly dropped a floor) gets a tested bound.
"""
import argparse
import unittest

from fake_transport import run_cli, vcalc


def floor(n):
    """(just below, at) for an integer floor."""
    return str(n - 1), str(n)


BASE = {
    "vm": ["vm", "--tb", "10"],
    "nas": ["nas", "--tb", "10"],
    "cloud": ["cloud", "--platform", "azure", "--tb", "10"],
}
# Flags that only apply in a context: the extra args that reach their rule.
CONTEXT = {
    "--archive-days": ["--archive", "--years", "1"],
    "--archive-immut": ["--archive", "--years", "1"],
    "--move-days": ["--repo", "hardened", "--capacity", "move", "--immut", "7"],
    "--capacity-immut": ["--repo", "hardened", "--capacity", "copy"],
    "--migrated-years": ["--forecast-years", "2"],
}
# flag: (below the floor, at the floor), per workload.
SHARED = {
    "--tb": ("0", "0.01"),
    "--reduction": ("-1", "0"),
    "--weeks": ("-1", "0"),
    "--months": ("-1", "0"),
    "--years": ("-1", "0"),
    "--immut": floor(vcalc.VAULT_MIN_IMMUT),
    "--growth": ("-100", "-99"),
    "--forecast-years": ("-1", "0"),
    "--migrated-years": ("-1", "0"),
}
SHARED_NO_IMMUT = {k: v for k, v in SHARED.items() if k != "--immut"}
BOUNDS = {
    "vm": {**SHARED, "--change": ("0.09", str(vcalc.MIN_CHANGE)), "--days": floor(vcalc.VAULT_MIN_DAYS),
           "--window": ("0", "0.5"), "--archive-days": floor(vcalc.ARCHIVE_MIN_MOVE),
           "--archive-immut": floor(vcalc.ARCHIVE_MIN_IMMUT),
           "--move-days": ("-1", "0"),  # 0: move on the first day (SCHEMA: --move-days >=0)
           "--capacity-immut": floor(vcalc.CAPACITY_MIN_IMMUT)},
    "nas": {**SHARED, "--change": ("-1", "0"), "--days": ("0", "1"), "--window": ("0", "0.5"),
            "--items-m": ("0", "1"), "--sources": ("0", "1")},
    # cloud has no --immut (any value exits 2, test_cloud_cli): --days carries the immutability floor
    "cloud": {**SHARED_NO_IMMUT, "--change": ("0.09", str(vcalc.MIN_CHANGE)), "--days": floor(vcalc.VAULT_MIN_DAYS)},
}
# Copy spec keys with a floor, checked by the copy engine's rules (a cloud copy is a vm run).
COPY_SHARED = {"immut": floor(vcalc.VAULT_MIN_IMMUT), "reduction": ("-1", "0"),
               "weeks": ("-1", "0"), "months": ("-1", "0"), "years": ("-1", "0")}
COPY_BOUNDS = {"vm": {**COPY_SHARED, "days": floor(vcalc.VAULT_MIN_DAYS)}, "nas": {**COPY_SHARED, "days": ("0", "1")}}
COPY_BOUNDS["cloud"] = COPY_BOUNDS["vm"]


def numeric_flags(cmd):
    sub = next(a for a in vcalc.parser()._actions if isinstance(a, argparse._SubParsersAction))
    return {o for a in sub.choices[cmd]._actions if a.type in (int, float) for o in a.option_strings}


def argv_for(cmd, flag, value):
    if flag == "--tb":
        return [*BASE[cmd][:-1], value]
    return [*BASE[cmd], *CONTEXT.get(flag, []), flag, value]


class TestNumericFloors(unittest.TestCase):
    def test_every_numeric_flag_has_a_bound(self):
        for cmd in BASE:
            with self.subTest(cmd=cmd):
                self.assertEqual(numeric_flags(cmd), set(BOUNDS[cmd]))

    def test_below_the_floor_exits_2_before_any_request(self):
        for cmd, bounds in BOUNDS.items():
            for flag, (below, _) in bounds.items():
                with self.subTest(cmd=cmd, flag=flag, value=below):
                    rc, out, err, fake = run_cli(argv_for(cmd, flag, below))
                    self.assertEqual((rc, out, fake.calls), (2, "", []))
                    self.assertIn(flag, err)

    def test_at_the_floor_the_flag_raises_no_error(self):
        for cmd, bounds in BOUNDS.items():
            for flag, (_, at) in bounds.items():
                with self.subTest(cmd=cmd, flag=flag, value=at):
                    rc, _, err, _ = run_cli([*argv_for(cmd, flag, at), "--dry-run"])
                    self.assertEqual(rc, 0, err)

    def test_copy_spec_keys_below_the_floor_exit_2(self):
        for cmd in BASE:
            for key, (below, at) in COPY_BOUNDS[cmd].items():
                with self.subTest(cmd=cmd, key=key, value=below):
                    rc, _, err, fake = run_cli([*BASE[cmd], "--copy", f"{key}={below}"])
                    self.assertEqual((rc, fake.calls), (2, []))
                    self.assertIn("copy1: ", err)
                    self.assertIn(key, err)
                with self.subTest(cmd=cmd, key=key, value=at):
                    rc, _, err, _ = run_cli([*BASE[cmd], "--copy", f"{key}={at}", "--dry-run"])
                    self.assertEqual(rc, 0, err)


if __name__ == "__main__":
    unittest.main()
