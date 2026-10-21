# ADR 013: Validate analytical SQL with pglast before restricted execution

Related issue: [#42](https://github.com/farisabujolban/lootern/issues/42).
Related decisions: [004, Psycopg and explicit SQL](004-use-psycopg3.md),
[005, agent orchestration](005-use-langchain.md), and
[006, FastAPI](006-use-fastapi.md).
Implementation design: [Tool contracts and database boundary](../design/chat-application.md#tool-contracts-and-database-boundary).

## Context and decision drivers

Lootern's agent needs to answer analytical questions involving joins and
aggregations over the Steam catalog and monthly player observations. ADR 005
retains a model-generated `execute_sql(query)` tool alongside schema lookup and
structured search. ADR 004 selects direct Psycopg access but deliberately leaves
the SQL execution policy to #42. A driver or an agent framework does not decide
which generated statements the application should execute.

At [revision 402181e](https://github.com/farisabujolban/lootern/tree/402181ef3e3a2062ad3b853db10c706cf7e82b83),
the application exposes schema inspection only. Its database helper uses a
read-only transaction and a five-second statement timeout. A reader role and
maintenance checks exist, but search, generated SQL, and a SQL parser are absent.
Those existing checks do not establish readiness for arbitrary generated queries.

The decision must preserve useful analytical SQL while limiting permitted
operations, database access, and resource use. PostgreSQL is the only selected
database. Cross-database translation and unrestricted SQL are outside the scope.
The application must reject unsupported syntax rather than assume it is safe.

## Decision and rationale

Use **pglast to parse analytical SQL, followed by an application-owned allowlist
validator, before execution through Psycopg under the restricted reader**.
The parser, database restrictions, and execution bounds form one execution policy.
Keep generated SQL disabled until the validator and effective-permission checks
pass. Failure to meet those conditions leaves the existing narrower capability
in place; it does not authorize a less restrictive fallback.

[pglast](https://pglast.readthedocs.io/en/latest/) exposes PostgreSQL statements
as an abstract syntax tree through libpg_query. That tree lets the application
inspect nested query structure using PostgreSQL parsing machinery. This fits a
PostgreSQL-only tool better than choosing a parser primarily for translation
between database dialects. This is a fit judgment, not a comparative benchmark.

Permit one SELECT statement within the documented subset, including approved
read-only common table expressions, joins, and aggregations. Inspect every nested
statement and expression. Reject writes, multiple statements, SELECT INTO, row
locks, and relations, functions, casts, operators, or syntax outside the policy.
Parsing success establishes syntax structure only. Object resolution, function
overloads, operator implementations, and implicit casts require additional
controls and verification against the deployed database.

Run accepted statements in short-lived read-only transactions with a fixed
search path, database-enforced timeouts, and bounded retrieval. Verify effective
reader privileges, including inherited and PUBLIC access, under
[#43](https://github.com/farisabujolban/lootern/issues/43). Keep maintenance
credentials separate. These controls remain necessary even when parsing succeeds.
The [design](../design/chat-application.md#tool-contracts-and-database-boundary)
owns the precise contracts, policy inventory, errors, limits, tests, and rollout.

## Alternatives and rationale

| Alternative | Benefit | Why rejected for the current scope |
| --- | --- | --- |
| [SQLGlot in PostgreSQL mode](https://sqlglot.com/sqlglot.html) | Structured query inspection and support for multiple dialects and transformations. | Portability and translation are not requirements. Choose PostgreSQL parsing machinery for this PostgreSQL-only policy, while accepting pglast's packaging and maintenance costs. |
| Predefined analytical queries only | A smaller, enumerable set of operations to implement and verify. | Restricts the open-ended analytical questions retained in the selected agent design. It would require an explicit capability revision rather than silently replacing `execute_sql`. |
| Keyword checks or [sqlparse](https://sqlparse.readthedocs.io/en/stable/) alone | Simple statement splitting, token inspection, or formatting. | sqlparse is non-validating. Prefixes and token denylists do not establish the required policy for nested SQL, functions, and object access. |
| Restricted database role and read-only transaction alone | PostgreSQL enforces important access and write restrictions. | Does not express the complete allowed-query subset or bound resource use by itself. Retain these controls alongside validation. |
| Continue schema inspection indefinitely | Avoids introducing generated SQL and a validator. | Does not deliver the analytical capability in ADR 005. Preserve it during implementation, rather than treating it as the completed target. |

These alternatives remain available for a future decision. Their rejection here
reflects the selected scope and constraints, not a claim that they are unusable
in other applications. No parser performance or validator-completeness benchmark
has been obtained.

## Consequences and boundaries

The agent retains flexible analytical queries, and the application owns an
explicit, testable boundary before database execution. The accepted costs are
maintaining the validator, rejecting some useful SQL until supported, and
coordinating parser, PostgreSQL, schema, and dependency upgrades. A SELECT query
can still be costly or analytically wrong. The policy does not prove answer
correctness, catalog completeness, or safe behavior of every database extension.

Before introducing the dependency, verify a pinned pglast release against the
supported Python, PostgreSQL, and container platforms. Its documentation lists
GPL version 3 or later; confirm the selected release's license and distribution
requirements before shipping it. Add dependency metadata and the uv lockfile
together during implementation. Selecting pglast does not establish compatibility,
license compliance, or a passing installation test.

Typed tool contracts, parameterized game search, initial configurable limits,
and automated contract/database testing are implementation requirements in the
existing chat design. They extend the selected architecture without replacing
ADRs 004 through 006 or requiring separate ADRs for each tool or numeric limit.
The midterm INSERT/UPDATE/DELETE demonstration and explicit maintenance workflow
remain independent of the agent's read-only tools.

## Follow-up and revisit conditions

Implement and test the documented SQL subset against an isolated PostgreSQL
database. Check supported joins and aggregations as well as denials, effective
privileges, timeouts, result bounds, and cleanup. Use deterministic model
substitutes for orchestration tests and opt-in live checks for representative
questions. Publishing this record establishes none of those implementation results.

Revisit if required questions cannot fit a maintainable subset, dependency or
distribution requirements cannot be met, PostgreSQL compatibility changes, or
another database dialect becomes a requirement. SQLGlot could then become more
appropriate; a deliberately smaller predefined-query product could also win.
Record an architectural replacement in a linked successor ADR and preserve this
rationale. Tune numeric limits through measured design changes when the execution
policy itself remains the same.
