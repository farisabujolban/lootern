# Instructions for coding assistants

## Read for the task

- Start with the [design index](docs/design/README.md) for implementation status,
  decisions, and the relevant detailed designs. The [proposal](docs/proposal.md)
  preserves submitted scope.
- Before catalog or query work, read the [import design](docs/design/catalog-import.md)
  and [metrics contract](docs/design/metrics.md). Follow the catalog choice in
  [ADR 002](docs/decisions/002-catalog-source.md).
- For application work, read the [chat design](docs/design/chat-application.md).
  The [integration design](docs/design/database-access.md) defines migrations, restricted access,
  and test database boundaries.
- Follow the [documentation conventions](README.md#documentation-conventions)
  when adding or consolidating Markdown.

## Working conventions

- Supported development environments are macOS, Linux, and WSL 2 on Windows.
  On Windows, run repository commands and Git hooks inside WSL 2 with Linux-installed
  tools. Follow the [WSL 2 setup](README.md#windows-setup-with-wsl-2); native Windows
  execution is outside the supported scope.

- Check code and configuration before claiming a feature, schema, or tool exists.
  Distinguish proposed behavior, accepted decisions, and verified implementation.
  Do not infer a populated database from a healthy container.
- Continue independent work while tracking unresolved choices in their issues.
  Do not treat a pending decision as a blanket approval requirement.
- Preserve existing `.env` settings, database volumes, and raw inputs. Keep
  cleaning outputs separate. Startup must not reset data or apply schema/seeds
  automatically. Keep database maintenance explicit and owner credentials out
  of the application.
- Keep credentials and datasets in `data/raw/` and `data/cleaned/` out of Git.
  Do not print passwords or connection strings containing them.
- Use uv for Python dependencies and pnpm for JavaScript dependencies. Commit
  metadata and lockfiles together; update lockfiles through their package manager.
- Update setup instructions when startup behavior changes and verify the
  affected commands.

## Run and verify

Use `.agents/skills/run-project/SKILL.md` when asked to start or verify the
project. Follow the [normal database setup](README.md#run-the-database) or
[application setup](README.md#application-setup) for the task.

Use the README's [check instructions](README.md#git-hooks-and-commit-messages)
for targeted checks and enforcement probes when changing check configuration.
Run `pnpm verify:push` before pushing; it requires running Docker. CI does not
replace the full local suite. If checks must be bypassed, document the skipped
checks, reason, and alternative verification in the PR description.
