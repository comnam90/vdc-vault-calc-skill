# Tests

```bash
python3 -m unittest discover -s tests   # offline, uses fixtures
python3 tests/live_cases.py             # live API; the weekly CI job runs this
```

- `fake_transport.py` is the main test seam. `run_cli(argv, responses)` runs `vcalc.main()` with `post` replaced by a fake. The fake records every `(endpoint, payload)` and answers with fixtures chosen by endpoint.
- `fixtures/*.json` are real responses from the live API, captured with synthetic inputs. Capture one with `python3 tools/probe.py --save tests/fixtures/<name>.json -- <vcalc args>` (one request; `--set` reaches shapes the CLI still rejects; `--tier performance|capacity` picks one request of a split SOBR).
  - `vm_vault_archive.json` matches the calculator web page (23.8 / 28.9).
  - `nas_vault.json` is a 50 TiB run with default settings.
  - `cloud_azure.json` and `cloud_aws.json` are `cloud --tb 31.9 --weeks 5 --months 12 --years 3` on each platform (37.5 / 39.9).
  - `vm_hardened.json` is `vm --repo hardened --tb 31.9`, which matches the web page's Advanced mode (Repository 33.4, Working space 10.93).
  - `vm_sobr_{copy,move,both}[_aws].json` are `vm --repo hardened --tb 31.9 --weeks 5 --months 12 --years 3 --capacity copy|move|both` (move and both with `--immut 14`, a window equal to the lock); `_aws` adds `--platform aws`. `vm_sobr_{move,copy}_archive.json` add `--archive` to `--capacity move|copy` at the defaults. `vm_sobr_split_{window,window_archive,local}.json` are the two requests of `--capacity move --immut 30` (same GFS), a split SOBR: the real 14-day window (with and without `--archive`), and the local request at window 30 with no archive.
  - `cloud_points_*.json` are the matching `/VmAgent` responses at block generation 10 / 25. These are the hybrid `cloud --points` requests.
- `fixtures/golden/` was captured from the CLI before the target-pipeline refactor. It pins dry-run, points and payload bytes for output without `--copy`.
- `live_cases.json` holds the known-good live cases. Edit it as text: each case is one object, with its arrays on one line, and re-serialising it rewrites the whole file. Any live figure the docs quote must be one of them. A failure in `live_cases.py` means the hosted calculator changed. CI runs it weekly, and on any pull request that touches `live_cases.json` or `vcalc.py`.
  - A CLI case (`args`, `lines`, `forbid`, `stderr`) runs `vcalc.py` and matches its output lines. Each `stderr` entry must start a stderr line; a case without `stderr` fails if anything reaches stderr.
  - A request case (`args`, `set`, `status`, `message`) sends the first request vcalc builds for `args`, with the `set` fields overridden by `tools/probe.py`, and expects that HTTP status. These pin what the calculator itself accepts or rejects, which the CLI never shows because it checks its rules first.
- `test_repo.py` holds the repo guardrails:
  - SKILL.md's line budget and its `allowed-tools` path;
  - the manifests;
  - the CHANGELOG against the plugin version;
  - the shape of the live cases;
  - that every output snippet SKILL.md and reference.md quote has its figures pinned by one live case.
- `test_bounds.py` gives every numeric flag, and every copy spec key with a floor, a value just below its floor (exit 2, no request) and the floor itself. A numeric flag missing from its `BOUNDS` table fails, so a new flag needs a row.
- `test_docs.py` checks the docs against the parser and the copy tables: every flag is in `SCHEMA` and reference.md, and `SCHEMA`, SKILL.md and reference.md list exactly what `COPY_INHERITS` inherits.
