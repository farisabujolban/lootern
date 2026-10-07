---
name: git-review
description: "Inspect branch history, merge conflicts, and proposed Git operations without modifying repository state."
---

# Review Git State

Inspect status, diffs, log, refs, and merge-base using read-only Git commands.
Protect existing staged, unstaged, and untracked changes. Identify the actual
target branch; do not assume staging or trunk exists.

Explain conflicting edits, affected callers, and a proposed resolution with
validation requirements. Use the destination's Ruff checks where relevant.
Do not run checkout, stash, reset, clean, merge, rebase, commit, push, or worktree
cleanup as part of this review. A later mutation request requires its own scope.
