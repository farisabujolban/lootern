# ADR 010: Deliver the built application in one Docker image

**Related decisions:** [ADR 006: FastAPI](006-use-fastapi.md),
[ADR 007: React frontend](007-use-react-typescript-vite.md),
[ADR 008: Repository tooling](008-use-pnpm-uv-turborepo.md), and
[ADR 009: SQL migrations](009-use-alembic-sql-migrations.md)

**Implementation design:** [Container delivery](../design/chat-application.md#container-delivery)

## Context and decision drivers

Lootern's built React files and FastAPI backend share one chat contract and
are served from the same origin under ADR 006. Distribution should package
matching frontend and backend versions with their dependencies, so running
the built application does not depend on a locally configured Node or Python
environment. PostgreSQL has a separate data lifecycle and existing Docker
setup.

The selected development workflow uses local Vite and FastAPI processes
through Turborepo. Container delivery should complement that workflow rather
than require image rebuilds for routine edits. Packaging and database
maintenance also need separate commands and credentials.

At [main revision 92c1fff](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
inspected October 13, 2026, [Compose](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/compose.yaml)
defines only PostgreSQL, with a persistent volume and health check. The
application is unimplemented and no application Dockerfile exists.

## Decision and rationale

Use **one application image containing FastAPI and the built React assets**,
with **Docker Compose coordinating the application and the existing PostgreSQL
service**. Keep PostgreSQL in its own container and persistent volume.
Group these choices because they define the application's delivery boundary.

Use a root Dockerfile with a
[multi-stage build](https://docs.docker.com/build/building/multi-stage/).
Build React with the pinned Node/pnpm toolchain, prepare locked Python
dependencies through [uv's Docker workflow](https://docs.astral.sh/uv/guides/integration/docker/),
and copy the web build and Python runtime artifacts into the final image.
Node, Vite, pnpm, and Turborepo are build tools; the normal application process
is the Python server. React's JavaScript runs in the browser.

FastAPI serves the copied assets and `/api/chat` using the existing contract.
The frontend does not need a separate runtime container or web server for
this scope. Frontend and backend changes require rebuilding the shared image;
this coupling matches their current delivery lifecycle.

Preserve local development: run PostgreSQL in Docker and Vite/FastAPI on the
host through `pnpm dev`. Run Alembic separately through the explicit uv-managed
maintenance workflow in ADR 009. The application entry point performs no
migrations, seed loading, or database resets.

Use [Compose service discovery](https://docs.docker.com/compose/how-tos/networking/)
for application-to-database connections and supply configuration at runtime.
Retain the existing database volume and Compose project identity. Default
published application access is local; container delivery does not select a
public hosting platform or replace the public-access design work.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| Host-only built application | All operators already maintain compatible Node/Python tooling | Remains useful for development and debugging. A container packages the runnable application dependencies and matching assets together. |
| Separate frontend and backend runtime containers | Independent releases or a dedicated static web server | Adds another service and routing configuration when FastAPI already serves the selected single-page interface. |
| Containerized Vite and FastAPI for all development | Host environment differences obstruct collaboration | Would require another development configuration for mounts, reloads, and debugging. Retain the established local workflow until a concrete need arises. |
| Application and PostgreSQL in one container | A disposable environment with no separate data lifecycle | Couples application replacement to database operation and conflicts with the existing independently persisted database service. |

## Consequences and boundaries

The runnable image carries compatible code and frontend assets without a
Node server. Operators need Docker, runtime settings, and a prepared database
to run the built system. Developers and initial database maintenance still
use the documented host toolchains. The accepted costs are image builds,
base-image updates, platform verification, and rebuilding both application
parts for a release.

Build from repository metadata and lockfiles, not host virtual environments
or prebuilt local assets. Use [build-context exclusions](https://docs.docker.com/build/concepts/context/)
to keep credentials, datasets, local dependency directories, and caches out
of image inputs. Copy only required artifacts into the final image and run
the service as a non-root user.

[Database readiness](https://docs.docker.com/compose/how-tos/startup-order/)
does not establish that tables, role grants, or seed data exist. Verify these
through their separate setup and migration checks. Application replacements
must preserve the database volume; reverting an image still requires
compatibility with the current schema revision.

This decision adds no Dockerfile, Compose service, image, or running container.
Exact base-image versions, runtime packaging, and application probe details
remain implementation work.

## Follow-up and revisit conditions

Implement the build and Compose application service after the application
can build and serve its assets. Follow the design for networking, configuration,
readiness, and acceptance checks. Verify a clean image build, static assets,
OpenAPI routes, chat calls, process shutdown, and database-volume preservation.
Document separate development, migration, and built-application commands.

Revisit if frontend delivery moves to static hosting, services acquire
independent release schedules, or host development becomes unreliable.
Container adoption does not require changing framework choices or adding
a cluster orchestration platform. A later delivery change should preserve
this rationale in a linked successor ADR.

## Implementation evidence

The [minimal integration design](../design/database-access.md#container-delivery) now applies this delivery boundary to the isolated fixture. [Startup instructions](../../README.md#run-the-built-application-in-docker) and [October 14 verification](https://github.com/farisabujolban/lootern/blob/0f0c7b205b25d33c659298deb84c66e5c1d7e54a/experiments/integration-poc/verification.md#october-14-container-delivery) describe the built image and observed checks. This implements container delivery for the proof of concept, not the full production data/application scope.

The application database transition retains this delivery boundary in root
`compose.yaml`. The app now uses the configured catalog database; historical
proof-of-concept verification above does not verify this transition.
