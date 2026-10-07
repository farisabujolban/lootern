# Interfaces for testability

- Accept external dependencies so tests can substitute system boundaries.
- Return results where possible instead of hiding them behind mutation.
- Keep public interfaces small; callers should not need internal state.
- Keep database/network side effects explicit and distinguish reads from writes.
