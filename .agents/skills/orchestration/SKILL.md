---
name: orchestration
description: "Coordinate explicitly requested parallel agent work or delegation for a multi-part repository task."
---

# Coordinate Work

Use delegation only when the user or applicable instructions authorize it and
the environment supplies agent tools. Otherwise perform the work directly.
Read AGENTS.md and partition tasks by independent responsibilities and files.
Pass the desired outcomes, scope, constraints, and verification requirements.

Preserve shared working-tree edits; avoid overlapping file ownership. Collect
results, inspect integration points, and validate the combined change using
existing tooling. Delegation does not grant permission to commit, push, install,
deploy, reset databases, or alter unrelated files. Report completed work and blockers.
