# Steam Dataset Application

Shared repository for the entire group project, from proposal and database
design through implementation, reports, and the final demonstration.

The project is a Python web application that uses an LLM agent and
PostgreSQL to answer natural-language questions about Steam games,
reviews, pricing, genres, tags, and player statistics. See
[the proposal](docs/proposal.md) for the submitted scope and planned tools.

## Project structure

```text
app/                   Application source code
sql/                   Database schema, sample data, and queries
docs/proposal.md        Application scope and requirements
docs/design.md          ER diagram references and design decisions
docs/midterm-report.md  Midterm submission
docs/final/             Final report and presentation materials
tests/                  Database and application checks
README.md               Setup and group workflow
```

The application and testing folders are reserved for later implementation.
The proposal specifies Python, pandas, PostgreSQL, and an LLM agent;
the orchestration details still need to be agreed before adding framework code.

## Dataset research

See [dataset inspection and mappings](docs/dataset-mapping.md) for verified
coverage, ER mappings, and gaps against the proposal. The reproducible
inspection is in `scripts/inspect_datasets.py`; local datasets live in
`data/raw/` and are excluded from Git.

## Milestones

### Proposal and design

Record the submitted proposal in `docs/proposal.md` and maintain the ER diagram
and design decisions in `docs/design.md`. Keep these updated as the project evolves.

### Midterm — October 23

- `sql/schema.sql`: Convert the proposal's ER diagram to PostgreSQL tables, keys, and constraints (4 points).
- `sql/seed.sql`: Populate the database with SQL INSERT statements (4 points).
- `sql/queries.sql`: Demonstrate multiple SELECT queries and INSERT, UPDATE, and DELETE operations tied to the proposal (4 points).
- `docs/midterm-report.md`: Report explaining the design, data, and queries.
- `docs/`: Store the ER diagram and final report here.

For the midterm, the group must demonstrate the SQL in a PostgreSQL console.
A GUI is not required for this phase.

### Implementation and final submission

Build the application in `app/`, add relevant checks in `tests/`, and store
final submission materials in `docs/final/`. Add the final rubric, deadlines,
and required features when the instructor provides them.

## Run the database

Create a dedicated local database once:

```sh
createdb database_project
```

Run the files in order from the repository root:

```sh
psql -X -v ON_ERROR_STOP=1 -d database_project -f sql/schema.sql
psql -X -v ON_ERROR_STOP=1 -d database_project -f sql/seed.sql
psql -X -v ON_ERROR_STOP=1 -d database_project -f sql/queries.sql
```

These files are starter placeholders. Fill them in using the group's proposal and ER diagram before the demonstration. Use a fresh dedicated database for each full rehearsal; the scripts are not intended to reset an existing database.

## Group workflow

1. Agree on table and column names before splitting the SQL work.
2. Assign owners for each milestone, including database work, application features, checks, and reports.
3. Make changes on a branch and submit a pull request for a teammate to review.
4. Keep the report and ER diagram consistent with the SQL.
5. Rehearse all scripts in order on a fresh database before submission.

Do not commit passwords, connection strings containing credentials, or personal data. Prefer synthetic data unless the proposal requires another source.

## Project details to complete

- Application: Steam Dataset Application; see `docs/proposal.md`.
- Group members: Arsene Babin, Diego Gayosso Hernandez, Faris Abujolban, Caden Foley.
- Group responsibilities:
- PostgreSQL version used for the demo:
- Instructor's submission format:
- Final requirements and deadline:
