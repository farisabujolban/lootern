# Mock system boundaries

Substitute external LLM/network clients, time, randomness, or filesystem access
where determinism matters. Inject dependencies instead of constructing clients
inside the code under test. Keep ordinary internal collaborators real when
practical; verify the public result rather than a mock's call history.

Database integration tests must use a dedicated disposable test database.
Never reset the developer's PostgreSQL database or volumes. Validate analytical
SQL using the destination's read-only tool policy, not a SELECT-prefix check.
