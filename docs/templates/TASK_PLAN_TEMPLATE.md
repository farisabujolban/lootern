# Task [ID]: [Outcome]

Copy this template into the relevant issue or PR. Keep completed task plans
out of the repository; update the owning design for durable contracts.

## Goal and scope

[Problem, desired behavior, explicit limits, and reason for the change.]

## Files and approach

| File | Create / Modify / Remove | Purpose |
| --- | --- | --- |
| [app/, scripts/, sql/, tests/, or docs/ path] | [Action] | [Reason] |

[Actual integration points and prerequisites; no assumed schema or framework.]

## Acceptance criteria

- [Observable behavior]
- `uv run --locked --no-sync ruff check .` passes.
- `uv run --locked --no-sync ruff format --check .` passes.
- [Relevant implemented test command, test count, and expected behavior]
- Database volumes, credentials, and raw datasets are preserved.

## Risks and migration

[Affected consumers, data compatibility, required decisions, and rollback limits.]
Examples are design sketches; adapt them to the current code.

## Handoff

[Files changed, behavior delivered, actual checks/results, and remaining blockers.]
Do not claim an empty test directory is a passing suite.
Do not commit, push, or deploy unless separately instructed.
