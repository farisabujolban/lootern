---
name: tdd
description: "Build features or fix bugs using test-first development when TDD or red-green-refactor is requested."
---

# Test-Driven Development

Test observable behavior through public interfaces. Work in vertical slices:
one failing behavior test, the smallest implementation that passes, then
refactor with the test green. Avoid writing a bulk suite against imagined APIs.

Read the repository's AGENTS.md and inspect its actual test setup first.
This repository currently uses uv and Ruff; its tests directory is a placeholder.
Do not claim tests passed when none ran. Choose a Python test runner only when
the task needs tests; get approval before installing new dependencies.
Keep tests under tests/, with names matching their behavior and module scope.
Use the existing runner if a suite has since been implemented.

Confirm ambiguous interface changes and critical behaviors with the user.
Existing authorization remains valid; routine implementation choices need no
second approval. Run lint and formatting checks before the completed suite:

```sh
uv run --locked --no-sync ruff check .
uv run --locked --no-sync ruff format --check .
```

For examples, read [tests.md](tests.md). For boundaries and dependency injection,
read [mocking.md](mocking.md) and [interface-design.md](interface-design.md).
Read [deep-modules.md](deep-modules.md) when simplifying a public interface and
[refactoring.md](refactoring.md) after tests pass. Do not commit or publish
unless separately instructed.
