"""tools/skill_eval.py: the auth preflight and the staged plugin (claude itself is faked)."""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import skill_eval  # noqa: E402

NOW = 2_000_000_000  # 2033, after every expired value below
LOGGED_IN = {"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": None}


class TestAuthProblem(unittest.TestCase):
    def test_logged_in_is_fine(self):
        self.assertIsNone(skill_eval.auth_problem(json.dumps(LOGGED_IN), now=1000))

    def test_logged_out(self):
        status = json.dumps({**LOGGED_IN, "loggedIn": False, "authMethod": "none"})
        self.assertIn("claude auth login", skill_eval.auth_problem(status, now=1000))

    def test_expired_login(self):
        for expires in (1_900_000_000_000, 1_900_000_000, "2030-01-01T00:00:00Z"):  # ms, s, ISO 8601
            with self.subTest(expires=expires):
                status = json.dumps({**LOGGED_IN, "loginExpiresAt": expires})
                self.assertIn("expired", skill_eval.auth_problem(status, now=NOW))

    def test_unexpired_login(self):
        status = json.dumps({**LOGGED_IN, "loginExpiresAt": "2999-01-01T00:00:00Z"})
        self.assertIsNone(skill_eval.auth_problem(status, now=NOW))

    def test_unreadable_status(self):
        self.assertIn("claude auth status", skill_eval.auth_problem("not json", now=1000))


class TestMain(unittest.TestCase):
    def run_main(self, status, argv=()):
        calls = []

        def fake_run(cmd, **kw):
            if cmd[:3] == ["claude", "auth", "status"]:
                return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(status))
            plugin = cmd[3]
            calls.append((cmd, sorted(os.listdir(plugin)), sorted(os.listdir(os.path.join(plugin, "evals")))))
            return subprocess.CompletedProcess(cmd, 0)

        err = io.StringIO()
        with mock.patch.object(skill_eval.subprocess, "run", fake_run), contextlib.redirect_stderr(err):
            rc = skill_eval.main(list(argv))
        return rc, err.getvalue(), calls

    def test_logged_out_exits_2_without_running_the_suite(self):
        rc, err, calls = self.run_main({**LOGGED_IN, "loggedIn": False})
        self.assertEqual((rc, calls), (2, []))
        self.assertIn("error: ", err)

    def test_runs_the_suite_on_a_staged_plugin(self):
        rc, _, calls = self.run_main(LOGGED_IN, ["--runs", "1"])
        self.assertEqual(rc, 0)
        (cmd, plugin_files, cases), = calls
        self.assertEqual(cmd[:3], ["claude", "plugin", "eval"])
        self.assertIn("evals", plugin_files)
        self.assertIn("skills", plugin_files)
        self.assertNotIn("results", cases)
        self.assertEqual(cmd[-2:], ["--runs", "1"])  # extra arguments pass through


if __name__ == "__main__":
    unittest.main()
