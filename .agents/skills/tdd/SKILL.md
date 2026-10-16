---
name: tdd
description: "Build features or fix bugs using test-first development when TDD or red-green-refactor is requested."
---

# Test-Driven Development

Test observable behavior through public interfaces. Work in vertical slices:
one failing behavior test, the smallest implementation that passes, then
refactor with the test green. Avoid writing a bulk suite against imagined APIs.

Read the repository's AGENTS.md and inspect its actual test setup first.
Use the existing pytest suite in `tests/` for Python and Vitest/React Testing
Library in `apps/web/src/` for frontend behavior. Run `pnpm test:unit` for
backend tests without PostgreSQL, or `pnpm --filter @lootern/web test` for web
tests. Use `pnpm test:isolated` for both apps with disposable PostgreSQL;
Docker must be running. Tests use deterministic provider substitutes.
Follow the [test instructions](../../../README.md#application-tests-and-production-startup-checks)
for setup and scope. Report the tests that actually ran; an empty selection
does not establish success. Reuse the installed runners and dependencies.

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
