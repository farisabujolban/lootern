# Midterm Report

**Application:** [Name]
**Group members:** [Names]
**Due:** October 23

## Application scope

Summarize the submitted proposal and the user tasks supported by the database.

## ER diagram and relational model

Include the ER diagram and describe the resulting tables, primary keys,
foreign keys, and constraints. Explain how relationships map to the tables
and record any assumptions or changes from the proposal.

Refer to `sql/schema.sql` for the implementation.

## Sample data

Explain how the data was generated or obtained. Identify external sources
if used, list row counts, and explain how the data covers the application.

Refer to `sql/seed.sql` for the INSERT statements.

The [catalog source proposal](catalog-selection.md) and
[validation appendix](catalog-validation/README.md) document the recommended
primary source, fallback, versions, hashes, and coverage limitations. The source
choice is awaiting group review; nothing has been loaded. Record the agreed
source, actual loaded counts, and query-specific exclusions here before submission.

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
