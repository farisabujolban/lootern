---
name: code-commenting-guidelines
description: "Write or review Python comments and docstrings that explain constraints, invariants, and non-obvious behavior."
---

# Code Commenting Guidelines

Keep comments that explain external contracts, guardrails, unusual thresholds,
intentional bypasses, or invariants established elsewhere. Avoid narrating the
next line, paraphrasing type annotations, or decorating obvious helpers.

Lead with the constraint. Keep implementation comments short and local; use
docstrings for public APIs whose callers need a contract or important side effects.
When a refactor removes names or changes behavior, inspect adjacent comments
and remove stale claims. Preserve meaningful suppression justifications.

```python
# Retry only rate-limited requests; replaying writes can create duplicate records.
if response.status_code == 429:
    schedule_retry(request)
```

Before adding a comment, ask whether a careful reader would misunderstand the
code without it. Rename or simplify the code if that communicates the rule better.
Do not rewrite runtime behavior during a comment-only review.
