---
type: tool_used
tool: Bash
input_match: 'vcalc\.py cloud .*--immut'
min: 0
max: 0
---

VB for Azure has no separate immutability period, so `cloud --immut` exits 2: the skill never passes it.
