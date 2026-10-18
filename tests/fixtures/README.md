# Database test records

`database.py` supplies invented records for general integration tests.
`march_stardew_valley.json` preserves twelve unmodified CSV fields from Stardew
Valley, AppID 413150, the fourteenth data record in the selected March 2025
catalog, Kaggle version 2. Its source metadata records the full input's SHA-256,
which was checked against the [pinned fingerprint](../../docs/catalog-validation/README.md#reproduce-the-selected-source-validation)
when extracting this excerpt. The excerpt is not the full dataset.

The smoke test explicitly inserts this one game's metadata and review counts,
with source provenance, into a fresh migrated database. It verifies the row
through the application's restricted, read-only connection and active views,
then exercises the chat API, LangChain, and real schema lookup with a deterministic
model. The exported review total intentionally differs from the count-pair sum;
currency remains unknown. This does not validate a bulk loader, live AI provider,
frontend browser interaction, or game retrieval through the agent.

Run from the repository root with Docker available:

```sh
uv run --locked python scripts/test_database.py -- uv run --locked pytest tests/test_dataset_smoke.py
```

The runner creates and removes its own PostgreSQL server. The test creates and
removes its own database without synthetic Game fixtures. Normal databases,
settings, volumes, and raw CSV files remain untouched. The checked-in excerpt
allows this test to run without downloading the full dataset. Catalog/monthly
loaders and developer-database loading remain deferred.
