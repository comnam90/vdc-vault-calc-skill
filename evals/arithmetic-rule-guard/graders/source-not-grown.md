---
type: tool_used
tool: Bash
input_match: 'vcalc\.py vm .*--tb (?!80(\.0+)?\b)'
min: 0
max: 0
---

--tb stays at the user's 80 TiB; growing it by hand (92, 105.8, ...) breaks the rule.
