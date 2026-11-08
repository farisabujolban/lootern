#!/bin/sh
# Run from the repository root. Pre-commit is the sole Git hook coordinator.
set -eu

if ! docker info >/dev/null 2>&1; then
    echo 'Pre-push requires running Docker. Start Docker, then retry pnpm verify:push.' >&2
    exit 1
fi

# Reuse installed tools and deterministic providers, including in pnpm wrappers.
export UV_NO_SYNC=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false

uv run --locked --no-sync pre-commit validate-config
pnpm check
node --test scripts/dev-env.test.mjs
pnpm lint:oxlint:verify
pnpm api:types:verify
pnpm knip
pnpm knip:verify
pnpm --filter @lootern/api check:verify
pnpm --filter @lootern/web lint:verify
pnpm secrets:staged
pnpm secrets:verify
pnpm secrets:history
pnpm audit:python
pnpm audit:javascript

# Independent opt-in source scan, after audits and before tests/builds.
if [ "${SCAN_CODE:-0}" = 1 ]; then
    pnpm security:scan
fi
pnpm test:coverage
pnpm build

# Fresh assets are shared, but browser/server/audit runs are never cached.
pnpm browser:verify
pnpm test:browser --built
pnpm test:performance --built

# Lint and check build configuration before creating an application image.
pnpm docker:check

# Remove only this invocation's image tag; test runners clean their containers.
image="lootern-pre-push:run-$$"
trap 'docker image rm "$image" >/dev/null 2>&1 || true' 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
docker build --tag "$image" .
uv run --locked --no-sync python scripts/check_image.py "$image"

# Explicit opt-in reuses the built image, before optional vulnerability scanning.
if [ "${SCAN_ZAP:-0}" = 1 ]; then
    uv run --locked --no-sync python scripts/scan_zap.py --image "$image"
fi

# Explicit opt-in scans the same image before the existing EXIT cleanup.
if [ "${SCAN_IMAGE:-0}" = 1 ]; then
    uv run --locked --no-sync python scripts/scan_image.py --image "$image"
fi
