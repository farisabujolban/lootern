# Midterm Report

**Application:** [Name]
**Group members:** [Names]
**Due:** October 23

## Application scope

Summarize the submitted proposal and the user tasks supported by the database.

### Price and review comparison

Replace proposal example 5 with a comparison of dataset snapshot prices and
positive-review percentages for Hades and Hollow Knight. Historical price
and review trends are deferred; monthly player-count analysis remains in
scope. The [design](design.md#price-and-review-snapshot-comparison) records
the rationale, evidence, and intended behavior.

[PR #46](https://github.com/farisabujolban/lootern/pull/46) verifies that both
titles occur in its proposed catalogs, but neither supplies verified
price/review history. This report does not yet contain executed comparison
results. When the demonstration is implemented, identify the adopted dataset
version and the titles' AppIDs, report the source review counts and derived
percentages, and verify currency and price meaning before making monetary
comparisons. State any unknown observation dates. Aggregate counts do not
establish recent-review sentiment or improvement after updates.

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
screenshots if required by the instructor.

## Group contributions

List each member's responsibilities and completed contributions.
