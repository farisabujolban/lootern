# Project Design

Maintain this document as the database and application evolve.

## ER diagram

[Add the diagram to this folder and link it here.]

## Relational schema

[Describe tables, keys, constraints, and how ER relationships map to tables.]

The executable schema is in `../sql/schema.sql`.

## Design decisions

The proposal and subsequent discussion specify PostgreSQL and a Python
web interface. The web framework, Docker setup, and agent orchestration
remain pending group decisions.

### Dataset findings awaiting group decisions

See [dataset inspection and mappings](dataset-mapping.md) for the full
research and [profile results](dataset-profile.json) for measured counts.

- The main catalog ends at May 2019; newer-release examples need another source.
- Only 60 of the monthly player dataset's 98 AppIDs join to that catalog.
- Monthly average concurrent players need a field distinct from average playtime.
- Playtime and owner ranges are catalog snapshots, not monthly observations.
- Verified DLC links and price/review history require additional sources or revised examples.

These findings are recorded for discussion; no schema changes have been
approved or implemented yet.

## Application design

[Once agreed, record the technology stack, components, and database integration.]
