"""Run the known-good cases in live_cases.json against the live calculator.

    python3 tests/live_cases.py

Each case runs vcalc.py with its args. Every entry in "lines" must match an
output line exactly, or be followed on that line by a space and more keys.
No output may contain a "forbid" substring. Exit 1 on any mismatch: the
hosted calculator changed. The weekly live CI job runs this file.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "plugin", "skills", "vdc-vault-calc", "scripts", "vcalc.py")


def load_cases():
    with open(os.path.join(HERE, "live_cases.json")) as f:
        return json.load(f)


def line_matches(expected, out_lines):
    return any(line == expected or line.startswith(expected + " ") for line in out_lines)


def check(case, out):
    """Problems with one case's output; empty when it matches."""
    lines = out.splitlines()
    problems = [f"missing line: {e}" for e in case["lines"] if not line_matches(e, lines)]
    problems += [f"forbidden text: {s}" for s in case.get("forbid", []) if s in out]
    return problems


def main():
    failed = 0
    for case in load_cases():
        run = subprocess.run([sys.executable, SCRIPT, *case["args"]], capture_output=True, text=True)
        problems = check(case, run.stdout) if run.returncode == 0 else [f"exit {run.returncode}: {run.stderr.strip()}"]
        print(f"{'FAIL' if problems else 'ok  '} {case['name']}")
        print("     " + run.stdout.strip().replace("\n", "\n     "))
        for p in problems:
            print(f"     -> {p}")
        failed += bool(problems)
    print(f"{failed} of {len(load_cases())} cases failed" if failed else "all cases match")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
