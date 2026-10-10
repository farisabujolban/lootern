# Midterm Report

**Application:** [Name]
**Contributors:** [Names]
**Demonstration target:** October 23

## Application scope

Summarize the submitted proposal and the user tasks supported by the database.

DLC relationships and developer DLC rankings are deferred from the current
implementation and demonstration. [ADR 003](decisions/003-defer-dlc.md) records
the rationale and supporting evidence; the [design](design/dlc-scope.md)
defines the revised model and implementation boundaries. Explain this change
from the submitted proposal when completing the report.

## ER diagram and relational model

Include the ER diagram and describe the resulting tables, primary keys,
foreign keys, and constraints. Explain how relationships map to the tables
and record any assumptions or changes from the proposal.

Refer to `sql/schema.sql` for the implementation.

## Sample data

Explain how the data was generated or obtained. Identify external sources
if used, list row counts, and explain how the data covers the application.

Refer to `sql/seed.sql` for the INSERT statements.

## SQL demonstrations

For each query, describe the application task, show the SQL, and record
the expected or observed result. Include multiple SELECT queries and
INSERT, UPDATE, and DELETE examples.

Refer to `sql/queries.sql` for the executable examples.

## Demonstration and verification

Record the PostgreSQL version and verify that the schema, inserts, and
queries run in order on a fresh database. Include console output or
screenshots that substantiate the observed results.

## Contributions

List each member's responsibilities and completed contributions.
