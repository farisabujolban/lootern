---
name: code-quality
description: "Audit or improve Python code quality in the Steam dataset application using existing Ruff checks and repository conventions."
---

# Python Code Quality

Read AGENTS.md and pyproject.toml. Reuse existing modules, commands, and
configuration before introducing an abstraction or dependency. Keep changes
within the requested scope; remove dead code instead of disabling checks.

Validate with the existing environment:

```sh
uv run --locked --no-sync ruff check .
uv run --locked --no-sync ruff format --check .
```

Fix failures in changed code without broad suppressions. Do not format unrelated
files. Report a missing environment; do not install dependencies without approval.
Run relevant implemented tests; inspect tests/ before claiming a suite exists.
No Python type checker is currently configured; do not invent a passing type gate.

Treat missing required configuration and broken invariants as explicit errors.
Handle optional values intentionally; avoid silent fallback data that looks real.
For SQL and agent work, enforce parameterized inputs, validated read-only analytics,
restricted database permissions, and answers grounded in retrieved results.
Check docs/design.md before assuming a framework, schema, or tool contract exists.
