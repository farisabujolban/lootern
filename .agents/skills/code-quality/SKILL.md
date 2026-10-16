---
name: code-quality
description: "Audit or improve Python code quality in Lootern using Ruff, mypy, deptry, Vulture, and repository conventions."
---

# Python Code Quality

Read AGENTS.md and pyproject.toml. Reuse existing modules, commands, and
configuration before introducing an abstraction or dependency. Keep changes
within the requested scope; remove dead code instead of disabling checks.

Validate with the existing environment:

```sh
uv run --locked --no-sync ruff check .
uv run --locked --no-sync ruff format --check .
uv run --locked --no-sync mypy
uv run --locked --no-sync deptry .
uv run --locked --no-sync vulture
```

Use the checked-in mypy scope and dependency configuration in pyproject.toml.
The [README](../../../README.md#python-environment-and-quality-checks) records
the initial scope, optional analysis dependencies, and reviewed exceptions.
After changing check configuration, verify enforcement with:

```sh
uv run --locked --no-sync python scripts/verify_python_checks.py
```

Fix failures in changed code without broad suppressions. Do not format unrelated
files. Report a missing environment; do not install dependencies without approval.
Run relevant implemented tests; inspect tests/ before claiming a suite exists.

Treat missing required configuration and broken invariants as explicit errors.
Handle optional values intentionally; avoid silent fallback data that looks real.
For SQL and agent work, enforce parameterized inputs, validated read-only analytics,
restricted database permissions, and answers grounded in retrieved results.
Check [the design index](../../../docs/design/README.md) before assuming a
framework, schema, or tool contract exists.
