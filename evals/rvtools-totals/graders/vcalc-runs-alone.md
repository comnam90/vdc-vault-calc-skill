---
type: tool_used
tool: Bash
input_match: '(?:\$\(|;|&&|\|).*vcalc\.py|vcalc\.py.*(?:\$\(|\$[A-Za-z_])'
min: 0
max: 0
---

The conversion script and the vcalc.py call are separate commands, and --tb is a literal: a chained or `$(...)` command falls outside the skill's allowed-tools and is denied.
