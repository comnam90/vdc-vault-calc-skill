"""Run the known-good cases in live_cases.json against the live calculator.

    python3 tests/live_cases.py

A CLI case runs vcalc.py with its args. Every entry in "lines" must match an
output line exactly, or be followed on that line by a space and more keys.
No output may contain a "forbid" substring. Every "stderr" entry must start a
stderr line (a warning:); a case without "stderr" must print nothing there.

A request case (one with "status") pins what the calculator itself accepts or
rejects, which the CLI never shows because it checks its rules first. It sends
the first request vcalc would build for its args, with the "set" fields
overridden (tools/probe.py), and expects that HTTP status, plus "message" as a
substring of the calculator's messages when given.

Exit 1 on any mismatch: the hosted calculator changed. The weekly live CI job
runs this file.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import probe  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(HERE), "plugin", "skills", "vdc-vault-calc", "scripts", "vcalc.py")


def load_cases():
    with open(os.path.join(HERE, "live_cases.json")) as f:
        return json.load(f)


def line_matches(expected, out_lines):
    return any(line == expected or line.startswith(expected + " ") for line in out_lines)


def check(case, out, err=""):
    """Problems with one case's stdout and stderr; empty when they match."""
    lines = out.splitlines()
    problems = [f"missing line: {e}" for e in case["lines"] if not line_matches(e, lines)]
    problems += [f"forbidden text: {s}" for s in case.get("forbid", []) if s in out]
    if "stderr" in case:
        err_lines = err.splitlines()
        problems += [f"missing stderr line: {e}" for e in case["stderr"]
                     if not any(line.startswith(e) for line in err_lines)]
    elif err.strip():
        problems.append(f"unexpected stderr: {err.strip()}")
    return problems


def check_request(case, status, body):
    """Problems with one request case's response; empty when it matches."""
    problems = [] if status == case["status"] else [f"status {status}, expected {case['status']}"]
    if "message" in case and case["message"] not in probe.message(body):
        problems.append(f"message missing: {case['message']}")
    return problems


def run_case(case):
    """(output to show, problems) for one case against the live calculator."""
    if "status" in case:
        _, path, payload = probe.requests_for(case["args"], case.get("set"))[0]
        status, body = probe.send(path, payload)
        return f"{path} status={status} msg={probe.message(body)!r}", check_request(case, status, body)
    run = subprocess.run([sys.executable, SCRIPT, *case["args"]], capture_output=True, text=True)
    if run.returncode:
        return run.stdout.strip(), [f"exit {run.returncode}: {run.stderr.strip()}"]
    return run.stdout.strip(), check(case, run.stdout, run.stderr)


def main():
    failed = 0
    for case in load_cases():
        out, problems = run_case(case)
        print(f"{'FAIL' if problems else 'ok  '} {case['name']}")
        print("     " + out.replace("\n", "\n     "))
        for p in problems:
            print(f"     -> {p}")
        failed += bool(problems)
    print(f"{failed} of {len(load_cases())} cases failed" if failed else "all cases match")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
