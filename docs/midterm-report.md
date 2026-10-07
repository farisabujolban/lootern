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

### Catalog candidate verification — October 7, 2026

The [catalog selection research](catalog-selection.md) recommends the March
2025 cleaned catalog, with 89,618 unique AppIDs, Hades/Hollow Knight/Stardew
Valley present, and 2,856 matches for the post-2020 Strategy and >90% positive
count-ratio example. The CSV was downloaded October 7, 2026; this is a March
2025 snapshot, not current 2026 data. Source URL, filename, input SHA-256,
field mappings, and limitations are recorded in that research and
[catalog-profile.json](catalog-profile.json).

This candidate has not yet been agreed by the group or loaded into the database.
Its currency remains unverified. Review-measurement discrepancies, missing
metadata, unmatched monthly records, historical trends, and DLC relationships
need the documented follow-up decisions. Replace this candidate section with
the agreed source and actual loaded row counts before submission.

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
