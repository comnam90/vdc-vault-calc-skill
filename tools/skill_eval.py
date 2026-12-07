"""Run the skill's eval suite (evals/) against the plugin with `claude plugin eval`.

Contributor tool, not part of the installed plugin. `claude plugin eval` only reads
an eval dir inside the plugin root, and anything in plugin/ ships to users, so the
suite lives in evals/ and this script stages plugin/ + evals/ in a temp dir:

    python3 tools/skill_eval.py                 # every case, each case's runs
    python3 tools/skill_eval.py --runs 1 --case 'sizing-*'

It checks `claude auth status` first and exits 2 with the fix when the CLI isn't
logged in or the login has expired: a headless run can't log in, and every case
would fail with "Failed to authenticate". A Claude desktop app session's login
doesn't carry over to the `claude` CLI in a shell, so log in there once with
`claude auth login`. Extra arguments pass through to `claude plugin eval`.
Results and the HTML report go to evals/results/ (git-ignored).

An eval run can't reach calculator.veeam.com: the harness confines its network
("a confined evaluation run"), so vcalc.py exits 3 there. Grade what the skill
decides (it fires, the command and flags it builds, asking versus running), never
figures; tests/live_cases.json checks the figures.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVALS = os.path.join(ROOT, "evals")
RESULTS = os.path.join(EVALS, "results")
LOGIN_FIX = "run `claude auth login` in a terminal, then rerun"
# The cases run the skill's own command; the skill's allowed-tools grants it, and
# this operator grant lets the eval sandbox pass it on.
ALLOW_TOOLS = ["--allow-tools", "Bash(python3:*)"]


def _epoch_seconds(expires):
    if isinstance(expires, (int, float)):
        return expires / 1000 if expires > 1e11 else expires  # epoch ms or s
    return datetime.datetime.fromisoformat(expires.replace("Z", "+00:00")).timestamp()


def auth_problem(status_json, now=None):
    """Why `claude auth status` output means a headless run would fail, or None."""
    try:
        status = json.loads(status_json)
    except ValueError:
        return f"couldn't read `claude auth status`; {LOGIN_FIX}"
    if not status.get("loggedIn"):
        return f"the claude CLI is not logged in; {LOGIN_FIX}"
    expires = status.get("loginExpiresAt")
    if expires is not None and _epoch_seconds(expires) <= (time.time() if now is None else now):
        return f"the claude CLI login has expired; {LOGIN_FIX}"
    return None


def main(argv):
    status = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True, check=False)
    problem = auth_problem(status.stdout)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        plugin = os.path.join(tmp, "plugin")
        shutil.copytree(os.path.join(ROOT, "plugin"), plugin)
        shutil.copytree(EVALS, os.path.join(plugin, "evals"), ignore=shutil.ignore_patterns("results"))
        cmd = ["claude", "plugin", "eval", plugin, "--trust-plugin", "--no-publish",
               "--output-dir", RESULTS, "--report", os.path.join(RESULTS, "report.html"),
               *ALLOW_TOOLS, *argv]
        return subprocess.run(cmd, check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
