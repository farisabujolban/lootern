# Project Design

## Current decisions and status

- The proposal specifies PostgreSQL and a Python web interface.
- Docker configuration is implemented, verified, and merged into `main`. See [the README](../README.md#run-the-database) for setup.
- The Python application and agent tools have not been implemented.
- The ER entities and relationships are described in [the proposal](proposal.md#data-model-and-er-design). The relational schema is not finalized; [schema.sql](../sql/schema.sql) is a placeholder.

## Choices awaiting the group

- Choose the catalog source and the treatment of player-data AppIDs that do not match it.
- Finalize the relational schema, separating playtime/owner snapshots from monthly concurrent-player measurements.
- Decide how to support DLC relationships and price/review history, or revise the affected example requests.
- Select the Python web framework and resolve LangChain versus a custom function-calling loop.
- Define agent tool input/output contracts, errors, SQL validation, and execution limits before agent integration.

[Dataset research](dataset-mapping.md) contains the verified mappings,
coverage limitations, and recommendations for those database decisions.
Dataset and schema decisions come first for the midterm; later agent choices
do not block independent database work.

Add agreed schema, architecture, and tool contracts here as the group decides
them. Keep the proposal as the record of submitted scope.
