---
name: bug-fix
description: "Investigate and fix a reported bug in this repository with a reproducible trigger and relevant validation."
---

# Bug Fix

Read AGENTS.md; trace the reported behavior through the existing implementation.
Record a reproducible trigger and distinguish root cause from symptoms.
Inspect relevant configuration and data assumptions before proposing changes.
Do not infer populated tables or a running app from placeholder files.

Make the smallest coherent fix within the request. Add a behavior regression test
when an actual test setup exists or the task calls for one. Validate affected
paths and the existing Ruff checks. Preserve developer credentials, raw datasets,
and database volumes. Report unresolved prerequisites with concrete evidence.
Do not commit, push, or deploy without separate instruction.
