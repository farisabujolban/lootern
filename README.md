# Database Midterm Project

Group project for the midterm due October 23.

## Deliverables

- `sql/schema.sql`: Convert the proposal's ER diagram to PostgreSQL tables, keys, and constraints (4 points).
- `sql/seed.sql`: Populate the database with SQL INSERT statements (4 points).
- `sql/queries.sql`: Demonstrate multiple SELECT queries and INSERT, UPDATE, and DELETE operations tied to the proposal (4 points).
- `docs/midterm-report.md`: Report explaining the design, data, and queries.
- `docs/`: Store the ER diagram and final report here.

The group must demonstrate the SQL in a PostgreSQL console. A GUI is not required.

## Run the project

Create a dedicated local database once:

```sh
createdb database_midterm
```

Run the files in order from the repository root:

```sh
psql -X -v ON_ERROR_STOP=1 -d database_midterm -f sql/schema.sql
psql -X -v ON_ERROR_STOP=1 -d database_midterm -f sql/seed.sql
psql -X -v ON_ERROR_STOP=1 -d database_midterm -f sql/queries.sql
```

These files are starter placeholders. Fill them in using the group's proposal and ER diagram before the demonstration. Use a fresh dedicated database for each full rehearsal; the scripts are not intended to reset an existing database.

## Group workflow

1. Agree on table and column names before splitting the SQL work.
2. Assign owners for the schema, sample data, queries, and report.
3. Make changes on a branch and submit a pull request for a teammate to review.
4. Keep the report and ER diagram consistent with the SQL.
5. Rehearse all scripts in order on a fresh database before submission.

Do not commit passwords, connection strings containing credentials, or personal data. Prefer synthetic data unless the proposal requires another source.

## Project details to complete

- Application name and description:
- Group members and responsibilities:
- PostgreSQL version used for the demo:
- Instructor's submission format:
