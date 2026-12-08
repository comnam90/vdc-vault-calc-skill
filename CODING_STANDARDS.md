# Coding standards

Rules a reviewer applies to a diff in this repo. Each one is a judgement call. The mechanical rules are tests, in `tests/test_repo.py` unless named:
- SKILL.md's line budget and its `allowed-tools` path;
- that the manifests parse;
- that the CHANGELOG matches the plugin version;
- that `VERSION` matches `plugin.json` (`tests/test_version.py`);
- that every numeric flag has a floor the CLI checks (`tests/test_bounds.py`);
- that the docs name every flag and agree on what a copy inherits (`tests/test_docs.py`).

## Output and behaviour

- **Terse by default.** The default output is one `key=value` line per target. Anything bigger goes behind a flag (`--points`, `--raw`, `--format json`).
- **Unchanged output stays byte-for-byte.** When a change adds a flag, output without that flag is identical to before. The golden files in `tests/fixtures/golden/` pin it.
- **Errors name settings as the user wrote them.** A CLI flag is named as `--days`. A key inside a `--copy` spec is named as `days`.
- **Every rule is checked before any request,** and fails with exit 2. A failed request exits 3 and prints nothing to stdout.

## Vault rules

- **Named constants for minimums.** VBR's minimums are named constants at the top of `vcalc.py` (`VAULT_MIN_*`, `ARCHIVE_MIN_*`, `MIN_CHANGE`). Rules use the constants, never bare numbers.
- **Minimums, plus documented maximums.** Higher values are allowed up to the limit VBR documents, so a rule adds an upper bound only where an official Veeam doc states one (for example hardened repository immutability 7–9999 days, Vault capacity tier immutability 30–999 days). Name a maximum as a constant, like a minimum.
- **A lifted rule keeps its floor.** A rule that is removed or relaxed often also enforced a bound nobody wrote down (`days >= immut` also kept `--days` above 0). Keep that bound as its own rule, with its row in `tests/test_bounds.py`.
- **Rule changes are sourced.** A changed rule or constant cites an official Veeam doc or a live API observation.

## Code shape

- **Standard library only.**
- **Extend through the tables.** New workload behaviour goes into the existing tables (`TARGETS`, `ENGINES`, the `COPY_*` tables), not a new branch inside `main()`. A new request shape is an `ENGINES` entry built by `engine_target`; its figures function takes `(data, args)`. A property of the target, such as local vs Vault, is a `Target` field, never a check on a figure key.
- **Exact payload names.** `/PublicCloud` silently drops misspelled keys, so its payload field names are pinned by a test.

## Docs travel together

- **One commit.** A change to CLI behaviour updates `SCHEMA` in `vcalc.py`, SKILL.md and reference.md in the same commit.
- **Changed behaviour leaves no stale claim.** A change that lifts, narrows or qualifies a flag's behaviour updates every mention of it: `SCHEMA`, SKILL.md, reference.md, and any `## [Unreleased]` CHANGELOG bullet it contradicts (amend that bullet; don't append a correction). Grep for the flag to find them.
- **Skill decisions have an eval.** A change to what SKILL.md tells the agent to decide (when to ask, which command or flags) adds or updates a case in `evals/`.
- **Live figures are checked.** A live figure quoted in the docs' prose is one of the cases in `tests/live_cases.json`, run with the command the prose gives, so the weekly job checks it. (Quoted output snippets are checked by a test.)
- **Changelog entries.** User-visible changes get a CHANGELOG entry under `## [Unreleased]`. Contributor-only changes are marked as not part of the installed plugin.
- **Say whose behaviour it is.** A claim in reference.md names its subject. Either it's what the calculator computes, pinned by a live case or a measurement, or it's what VBR, VB for Azure or VB for AWS does, cited to helpcenter. One doesn't stand in for the other. "The calculator lays out 35 points" is a calculator claim. "Vault holds 35 points" makes it a VBR claim that the docs contradict.
- **Public sources only.** Cite only public API behaviour and official Veeam docs, never internal upstream source.

## Tests

- **Through the entry point.** New behaviour is tested through the CLI with `tests/fake_transport.py`. Tests assert on the exit code, stdout and stderr, and the recorded `(endpoint, payload)` pairs, not on internal helpers.
- **Live fixtures.** New fixtures are live API responses captured with synthetic inputs, written by `tools/probe.py --save`.
- **New request shapes are UI-checked.** A PR that sends a payload flag combination no released command sends yet, or a relationship between values that a CLI rule used to reject (e.g. `capacityTierDays` below `immutablePerfDays` when the move-window rule was lifted), records a web UI check (`docs/agents/ui-check.md`) in its Evidence. If it skips the check, its Evidence names the already-checked shape it reuses and says what differs.
