---
name: comment-audit
description: "Audit comments on a requested Python diff, reporting proposed cuts, rewrites, or missing guardrails."
---

# Audit Comments

Default to report-only. Resolve an explicit base ref or requested file scope.
For working-tree review include new files; on a clean tree ask for or determine
the intended comparison instead of assuming a staging branch.

Read [code-commenting-guidelines](../code-commenting-guidelines/SKILL.md).
Look for code narration, redundant type descriptions, stale names, unnecessary
internal docstrings, and missing external-contract or invariant explanations.
Cite file/line, proposed action, reason, and before/after text.

Edit comments only when requested; preserve runtime logic and directive meaning.
Run existing Ruff checks after edits. No personal home-directory policy, fixed
model, subagent, Git write, or external review submission is required.
