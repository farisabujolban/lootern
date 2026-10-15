# ADR 004: Use Psycopg 3 for PostgreSQL access with explicit SQL

**Related issue:** [#41](https://github.com/farisabujolban/lootern/issues/41)

**Related decision:** [ADR 009: Alembic SQL migrations](009-use-alembic-sql-migrations.md)

## Context and decision drivers

Lootern's Python application needs to send queries to PostgreSQL and retrieve
results for its LLM agent. The [proposal's database tools](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#proposed-tools)
include schema lookup, structured game search, and analytical SQL execution.
A database driver handles communication between Python and PostgreSQL; it
does not choose the queries or provide the agent orchestration.

The application needs direct control over joins, filters, aggregations,
and constraints. Explicit SQL keeps those operations visible and allows
queries to be checked against PostgreSQL console results. The current tools
need query execution and result retrieval rather than persistent Python
object models or a query-building abstraction.

## Decision and rationale

Use **Psycopg 3 directly** for the Python application's PostgreSQL access.
Keep database access behind application-owned tools and a shared database
module. Write structured tool queries as SQL rather than generating them
through an ORM or a high-level query builder.

Schema migration connectivity uses SQLAlchemy through Alembic as defined
in ADR 009. That separate maintenance process does not change the application's
direct Psycopg access or introduce ORM/query-builder application queries.

Psycopg [executes SQL and returns results](https://www.psycopg.org/psycopg3/docs/basic/usage.html),
which preserves the SQL-focused workflow while connecting the interface
to the database. Bind input values separately through the driver's
[parameterized query interface](https://www.psycopg.org/psycopg3/docs/basic/params.html).
Parameter binding and safe identifier quoting support explicit SQL; they do
not replace query design.

Keep schema, seed inserts, and example queries in the repository's SQL
files. Model-generated analytical SQL remains subject to the proposal's
read-only validation and restricted database access. Psycopg does not provide
those application policies automatically.

Psycopg supports [synchronous and asynchronous access](https://www.psycopg.org/psycopg3/docs/advanced/async.html).
This leaves the application's execution model open without requiring another
driver. This ADR does not select a web framework, frontend, or orchestration
framework, or resolve all of #41.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| Console-only database access | Manual database inspection and query verification | Does not connect the Python interface to PostgreSQL. |
| [asyncpg](https://magicstack.github.io/asyncpg/current/) | An application using asynchronous database operations throughout | Async-only access is not an established requirement; Psycopg supports both execution models. |
| [psycopg2](https://www.psycopg.org/docs/) | An existing application already depending on Psycopg 2 | Lootern has no existing driver integration to preserve; Psycopg 3 provides the selected synchronous and asynchronous interfaces. |
| [pg8000](https://pypi.org/project/pg8000/) | A deployment needing a pure-Python driver | No such deployment constraint has been identified. |
| [SQLAlchemy Core or ORM over a driver](https://docs.sqlalchemy.org/en/21/intro.html) | Shared query-building abstractions or persistent Python object models | Adds a database layer beyond the current SQL execution needs. Core can execute handwritten SQL, but still needs a driver. |

These alternatives are technically viable. The choice favors explicit SQL
and a small database access layer. It does not claim a measured performance
advantage over the alternatives.

## Consequences and boundaries

Queries stay readable as SQL and can be checked against console results.
Parameterized application queries require representative values when
reproduced in the console. The application must manage connection lifetime,
transactions, error handling, and any connection pooling it needs. Handwritten
queries must be maintained when the schema changes.

Parameter binding does not make arbitrary generated SQL read-only. Tool
contracts, SQL validation, and execution limits belong to
[#42](https://github.com/farisabujolban/lootern/issues/42); restricted database
permissions belong to [#43](https://github.com/farisabujolban/lootern/issues/43).
Data population and maintenance operations remain separate from the agent's
read-only analytical tool.

At the [inspected repository revision](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
the Python application is unimplemented and
[runtime dependencies are empty](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/pyproject.toml).
This record defines the choice; it does not install Psycopg, populate the
database, or establish a tested application connection.

## Follow-up and revisit conditions

Reference this record from the design index when integrating the decision.
During application implementation, add Psycopg through the project's uv
workflow, commit dependency metadata and the lockfile together, and verify
the database tools against the agreed schema. Select the package version,
installation variant, execution model, and connection policy at that point.

Revisit if deployment constraints require a different driver, measured
workloads expose a driver limitation, or new requirements justify SQLAlchemy
for application queries or an ORM. A later replacement should preserve this rationale in
a linked successor ADR.
