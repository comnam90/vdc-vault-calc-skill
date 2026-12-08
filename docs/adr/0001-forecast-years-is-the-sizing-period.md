# `--forecast-years` is the sizing period, not the calculator's projection years

The calculator's "projection years" grows the source, then sizes full GFS retention on it as if every restore point existed from day one. So "7 yearlies, size year 1" counted 7 yearlies against year-1 data. Users read the forecast as the period they are buying for, and the results came out oversized. We decided `--forecast-years N` means the sizing period. The CLI prints one row per year *y* = 1..N, grows the source for *y* years, and caps GFS retention at the points kept by the end of year *y*, plus any migrated history. `--forecast-years 0` (the default) keeps full retention on today's source.

## Considered options

- **A separate `--sizing-years` flag next to `--forecast-years`.** Rejected: both flags would mean "how many years ahead we size", and that overlap is how the bad result happened.
- **Skill-text only, with the model computing the caps.** Rejected: it breaks the skill's rule that the model never computes results (storage, growth, GFS caps) itself, and per-year runs with copies get error-prone.

## Consequences

- `--forecast-years` no longer matches the web UI's projection years. A UI cross-check has to set GFS to the capped values, or use `--migrated-years` ≥ the retention years. That covers all history, and it reproduces the calculator's behaviour.

_Amended for #85: the skill rule cited under "Considered options" now limits results, not inputs; the decision is unchanged._
