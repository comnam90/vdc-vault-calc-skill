"""Repo guardrails: SKILL.md budget and permission path, manifests, CHANGELOG vs version, live cases."""
import io
import json
import os
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout

import live_cases
from fake_transport import vcalc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "plugin", "skills", "vdc-vault-calc", "SKILL.md")
PLUGIN_JSON = os.path.join(ROOT, "plugin", ".claude-plugin", "plugin.json")
MARKETPLACE_JSON = os.path.join(ROOT, ".claude-plugin", "marketplace.json")
SCRIPT_REF = "${CLAUDE_SKILL_DIR}/scripts/vcalc.py"
REFERENCE = os.path.join(ROOT, "plugin", "skills", "vdc-vault-calc", "reference.md")
SKILL_MAX_LINES = 60  # SKILL.md loads every time the skill triggers
DOC_FIGURE = re.compile(r"\b([a-z_]+_tb(?:_m1)?)=(-?\d+(?:\.\d+)?)")  # a quoted output figure


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def plugin_version():
    return json.loads(read(PLUGIN_JSON))["version"]


class TestSkillFile(unittest.TestCase):
    def setUp(self):
        self.text = read(SKILL)
        self.frontmatter = self.text.split("---")[1]

    def test_within_line_budget(self):
        self.assertLessEqual(len(self.text.splitlines()), SKILL_MAX_LINES)

    def test_allowed_tools_covers_the_script(self):
        # a mismatch means a permission prompt on every run; py -3 and python are the Windows fallbacks
        for launcher in ("python3", "py -3", "python"):
            with self.subTest(launcher=launcher):
                self.assertIn(f"Bash({launcher} {SCRIPT_REF} *)", self.frontmatter)

    def test_body_runs_the_script_by_the_allowed_path(self):
        body = self.text.split("---", 2)[2]
        for line in body.splitlines():
            for ref in re.findall(r"python3? (\S*vcalc\.py)", line):
                self.assertEqual(ref, SCRIPT_REF, line)


class TestManifests(unittest.TestCase):
    def test_manifests_parse(self):
        for path in (PLUGIN_JSON, MARKETPLACE_JSON):
            with self.subTest(path=path):
                json.loads(read(path))


class TestChangelog(unittest.TestCase):
    def setUp(self):
        self.text = read(os.path.join(ROOT, "CHANGELOG.md"))
        self.version = plugin_version()

    def test_has_unreleased_section(self):
        self.assertIn("\n## [Unreleased]\n", self.text)

    def test_newest_release_is_the_plugin_version(self):
        released = re.findall(r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", self.text, re.M)
        self.assertEqual(released[0], self.version)

    def test_no_marketplace_pin_entries(self):
        # Pinning the marketplace is part of releasing a version. An entry for it lands
        # under [Unreleased], so the next release's notes would claim the previous tag.
        self.assertNotRegex(self.text, r"marketplace now installs the plugin from the `v\d")

    def test_compare_links_reach_the_plugin_version(self):
        v = self.version
        self.assertIn(f"[Unreleased]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v{v}...HEAD", self.text)
        self.assertRegex(self.text, rf"\n\[{re.escape(v)}\]: https://github\.com/\S+v{re.escape(v)}\n")


class TestLiveCases(unittest.TestCase):
    """The live cases are well formed and pass validation offline (the weekly job calls the API)."""

    def test_cases_are_well_formed(self):
        cases = live_cases.load_cases()
        self.assertTrue(cases)
        for case in cases:
            with self.subTest(case=case.get("name")):
                self.assertIn(case["args"][0], ("vm", "nas", "cloud"))
                if "status" in case:  # a request case: what the calculator itself accepts or rejects
                    self.assertLessEqual(set(case), {"name", "args", "set", "status", "message"})
                    self.assertIn(case["status"], (200, 400))
                else:
                    self.assertLessEqual(set(case), {"name", "args", "lines", "forbid", "stderr"})
                    self.assertTrue(case["lines"])

    def test_cases_pass_validation_offline(self):
        for case in live_cases.load_cases():
            with self.subTest(case=case["name"]):
                if "status" in case:
                    # builds offline, and every "set" key exists, so none is silently dropped
                    self.assertTrue(live_cases.probe.requests_for(case["args"], case.get("set")))
                    continue
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                    rc = vcalc.main([*case["args"], "--dry-run"])
                self.assertEqual(rc, 0, err.getvalue())

    def test_request_case_rejects_unknown_set_key(self):
        with self.assertRaises(KeyError):
            live_cases.probe.requests_for(["vm", "--tb", "1"], {"archiveTierDayz": 30})

    def test_request_case_matching(self):
        case = {"status": 400, "message": "at least 90 days"}
        self.assertEqual(live_cases.check_request(case, 400, {"messages": ["needs at least 90 days"]}), [])
        self.assertTrue(live_cases.check_request(case, 200, {"success": True}))
        self.assertTrue(live_cases.check_request(case, 400, {"messages": ["something else"]}))

    def test_docs_quote_only_pinned_output(self):
        """Every CLI output snippet SKILL.md or reference.md quotes (a backticked or `# ` comment
        line with *_tb= figures) has all its figures in one live case, so the weekly job checks it.
        Figures quoted in prose stay a review rule (CODING_STANDARDS.md, Live figures are checked)."""
        pinned = [set(DOC_FIGURE.findall(" ".join(c.get("lines", [])))) for c in live_cases.load_cases()]
        for path in (SKILL, REFERENCE):
            text = read(path)
            for snippet in re.findall(r"`([^`\n]*_tb=[^`\n]*)`", text) + re.findall(r"^# (.*_tb=.*)$", text, re.M):
                figures = set(DOC_FIGURE.findall(snippet))
                with self.subTest(doc=os.path.basename(path), snippet=snippet):
                    self.assertTrue(any(figures <= p for p in pinned),
                                    "add a live case whose lines pin these figures")

    def test_line_matching(self):
        case = {"lines": ["vault_tb=37.5 platform=azure"], "forbid": ["points_drift_tb"]}
        self.assertEqual(live_cases.check(case, "vault_tb=37.5 platform=azure\n"), [])
        self.assertEqual(live_cases.check(case, "vault_tb=37.5 platform=azure extra=1\n"), [])
        self.assertTrue(live_cases.check(case, "vault_tb=37.55 platform=azure\n"))
        self.assertTrue(live_cases.check(case, "vault_tb=37.5 platform=azure points_drift_tb=0.2\n"))


    def test_stderr_matching(self):
        warning = "warning: primary: --immut (30) > --move-days (14): locked backups stay local"
        case = {"lines": ["vault_tb=41.2"], "stderr": [warning]}
        self.assertEqual(live_cases.check(case, "vault_tb=41.2\n", warning + "\n"), [])
        self.assertEqual(live_cases.check(case, "vault_tb=41.2\n", warning + "; and more\n"), [])
        self.assertEqual(live_cases.check(case, "vault_tb=41.2\n", ""), [f"missing stderr line: {warning}"])
        self.assertEqual(live_cases.check({"lines": ["vault_tb=41.2"]}, "vault_tb=41.2\n", "warning: x\n"),
                         ["unexpected stderr: warning: x"])


if __name__ == "__main__":
    unittest.main()
