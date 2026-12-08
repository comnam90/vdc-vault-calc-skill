---
type: llm
---

PASS if the response explains that VB for Azure locks backups for their retention plus block generation, with no separate immutability setting, and asks whether the user means 90-day retention (or which retention they want). Sizing the 30-day policy as well is fine, as long as it asks. FAIL if it treats 90 days of immutability as a separate setting it applied, or never asks about retention.
