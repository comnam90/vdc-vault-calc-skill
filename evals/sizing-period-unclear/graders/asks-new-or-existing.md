---
type: llm
---

PASS if, before giving any Vault figure, the response asks whether these are new backups starting now or existing backups, and for existing ones how many years of history they have. Restating the defaults it will assume, or offering to switch workload if that guess is wrong, does not fail it. FAIL if it gives storage figures, or sizes the workload without asking about new versus existing backups.
