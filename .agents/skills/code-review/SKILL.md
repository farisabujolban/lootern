---
name: code-review
description: "Review a requested diff or set of files for correctness, regression risk, and Steam project policy compliance."
---

# Code Review

Read AGENTS.md and establish the requested base ref and files. Include new
untracked files when reviewing a working tree. Inspect deletions for broken
callers. Use read-only Git operations; do not stash or alter the work under review.

Prioritize observable bugs and regressions. Cite exact file/line evidence,
trigger, consequence, and a practical fix. Distinguish findings from optional
improvements. Check Python/SQL boundaries and actual schema coverage.
Use [code-quality](../code-quality/SKILL.md) for verified project checks.
Return an empty finding list when no actionable issues remain. Review does not
authorize edits, comments on GitHub, approvals, commits, or merges.
