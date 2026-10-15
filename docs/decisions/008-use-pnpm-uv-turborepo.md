# ADR 008: Use a monorepo with pnpm, uv, and Turborepo

**Related issue:** [#41](https://github.com/farisabujolban/lootern/issues/41)

**Related decisions:** [ADR 006: FastAPI](006-use-fastapi.md) and
[ADR 007: React frontend](007-use-react-typescript-vite.md)

**Implementation design:** [Chat application](../design/chat-application.md)

## Context and decision drivers

Lootern's React frontend and Python backend share a chat contract and must
be verified together. Keeping their code, SQL, configuration, and documentation
in one repository allows a change to that contract to include both sides.
The frontend needs JavaScript dependency management and build tooling; the
backend and data scripts already have a root Python project managed with uv.

The development workflow should offer consistent entry points for running
the apps and checks without replacing their native tools. Task coordination
and dependency management have separate responsibilities. A monorepo is
possible with ordinary directories and scripts; it does not require Turborepo.

At the [inspected main revision](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
the application is a placeholder and JavaScript workspace tooling is absent.
The root [Python configuration](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/pyproject.toml)
uses uv with `package = false`; no separate Python package layout is established.

## Decision and rationale

Use **one repository with pnpm for JavaScript dependencies, uv for Python
dependencies, and Turborepo for task coordination**. Group these choices
because they define one repository development workflow.

Place the React app in `apps/web/` and the FastAPI app in `apps/api/`.
Retain the existing root `pyproject.toml` and `uv.lock` for the Python
application and data scripts. Retain SQL, data, scripts, and documentation
at the root. Introduce shared packages only when multiple consumers need them.

Declare the app directories in [pnpm's workspace configuration](https://pnpm.io/workspaces).
Commit the root JavaScript manifest and `pnpm-lock.yaml`, with unique private
manifests for the apps. Maintain the Python and JavaScript lockfiles through
their respective package managers. Pin supported tool versions during setup.

Follow [Turborepo's workspace structure](https://turborepo.dev/docs/crafting-your-repository/structuring-a-repository)
with a root `turbo.json` and a `package.json` in each app. The API manifest
is a task wrapper: its scripts invoke uv against the root Python project.
It does not list Python libraries as JavaScript dependencies or make the
backend a Node.js service.

Turborepo [runs matching package scripts](https://turborepo.dev/docs/crafting-your-repository/configuring-tasks).
Use it to coordinate development, builds, and checks. Python dependencies,
imports, and database state are outside its JavaScript package graph and
must be handled explicitly. The apps remain separate processes connected
through HTTP; repository tooling does not combine their runtimes.

Set development tasks to [persistent and uncached](https://turborepo.dev/docs/reference/configuration).
Start with Python tasks uncached. Enable local frontend build caching only
after verifying its source, configuration, environment inputs, and `dist/`
outputs. Database- and live-provider-dependent checks remain uncached.
Remote caching is outside the initial setup.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| One repository with direct scripts and no Turborepo | A small project whose commands need little coordination | This remains viable and has fewer configuration files. Turborepo provides one task vocabulary and a path to selective caching, accepting extra setup. |
| npm or Yarn for the frontend, retaining uv | An established JavaScript workflow already using either manager | There is no existing JavaScript lockfile or workflow to preserve. pnpm supplies the selected workspace approach; no performance benchmark decides this choice. |
| Separate frontend and backend repositories | Independent access controls or release lifecycles | The current chat contract and delivery are coordinated. Separate repositories would require cross-repository integration for ordinary application changes. |
| Separate Python projects or a uv workspace | Independently packaged Python services or conflicting dependency sets | One API and related data scripts can retain the existing root project. A second Python dependency boundary has no established need. |

## Consequences and boundaries

Frontend and backend changes can be reviewed together, with common task entry
points and separate dependency ownership. The accepted cost is maintaining
two toolchains, two lockfiles, and task wrappers. Turborepo does not install
Python or PostgreSQL, start the database automatically, or manage deployments.

Cache configuration must reflect all inputs. Before caching a Python task,
account for root Python metadata, the lockfile, interpreter and tool versions,
source files, SQL/configuration where relevant, and external state. A cache
hit must not stand in for running a live database or provider check.

Pass backend configuration only to backend tasks using explicit
[environment handling](https://turborepo.dev/docs/crafting-your-repository/using-environment-variables).
Keep credentials out of web builds, task output, and committed files.
Generated artifacts and [cached logs](https://turborepo.dev/docs/crafting-your-repository/caching)
must not contain secrets or private conversation data.

This record documents the tooling choice. It does not move files, add
dependencies, generate lockfiles, or establish that the workspace runs.

## Follow-up and revisit conditions

Implement the layout and commands described in the application design.
Verify that a fresh checkout can install both dependency sets, run the two
development processes, build the web app, and serve its output through FastAPI.
Check wrapper working directories, shutdown behavior, environment propagation,
and cache invalidation before reporting the workflow as implemented.

Revisit Turborepo if maintaining wrappers costs more than the task coordination
provides. Revisit repository or Python-project boundaries if services acquire
independent dependencies, releases, or access requirements. A tooling change
does not require separating the repository or rewriting application behavior.
