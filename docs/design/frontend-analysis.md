# Frontend checks and advisory React review

The frontend analysis tools extend the repository workflow under
[ADR 007](../decisions/007-use-react-typescript-vite.md) and
[ADR 008](../decisions/008-use-pnpm-uv-turborepo.md). Knip runs in the local
pre-push suite. React Doctor is an explicit advisory scan. The root README owns
[hook setup and local-versus-CI coverage](../../README.md#git-hooks-and-commit-messages).

## Reproduce the checks

Use Node 22.22.0 and pnpm 10.29.2. Install with
`pnpm install --frozen-lockfile`, then run from the repository root:

```sh
pnpm --filter @lootern/web check
pnpm --filter @lootern/web lint:verify
pnpm knip
pnpm knip:verify
pnpm react-doctor
# Optional structured report, outside tracked source:
pnpm react-doctor --json --json-out /tmp/lootern-react-doctor.json
```

Knip and React Doctor are exact development dependencies with committed lockfile entries:
Knip 6.41.0 at the root and React Doctor 0.9.18 in `apps/web`. The root Node
minimum is 22.13.0 to cover React Doctor's requirement; the verified version
remains 22.22.0. Neither command uses an unpinned download. The container's
final runtime remains Python plus built frontend assets.

## Type checking, lint, and formatting

Both application and Vite TypeScript configurations explicitly enable `strict`.
Root `pnpm check` verifies generated API-type drift before dispatching package
checks. Direct web-package checks consume committed types without comparing them
to Python. See the [type-generation design](chat-application.md#generated-frontend-types-and-validation)
for that boundary.

`pnpm --filter @lootern/web lint` checks application and test TypeScript with
typescript-eslint's recommended type-aware rules, React's recommended Hooks
rules, and recommended JSX accessibility rules. It also rejects unknown,
conflicting, duplicate, deprecated, and noncanonical classes. JavaScript tooling
uses general correctness rules with Node.js globals; TypeScript tooling gets
type-aware checks through the Vite configuration project. `dist/`, `coverage/`,
and `src/generated/` are excluded from linting. Keep TypeScript tests in `src/`
or `tests/`, which are included in the application project.

ESLint and `@eslint/js` are pinned to 9.39.5 because JSX accessibility plugin
6.10.2 declares support through ESLint 9. The registry marks ESLint 9 deprecated;
revisit ESLint 10 when that plugin declares compatibility. typescript-eslint
8.71.2 supports TypeScript 6.0 and ESLint 9; Hooks 7.1.1 and Tailwind 4.9.1 also
declare ESLint 9 support. These checks extend the tooling selected in
[ADR 007](../decisions/007-use-react-typescript-vite.md) and
[ADR 008](../decisions/008-use-pnpm-uv-turborepo.md).

`pnpm --filter @lootern/web lint:fix`
applies available fixes. `pnpm --filter @lootern/web format` formats frontend
source and sorts classes using the official Tailwind Prettier plugin, including
shared `cn()` and `cva()` class definitions.
Run `pnpm --filter @lootern/web check` after fixing. Class names must be complete
strings rather than concatenated fragments so Tailwind can detect them.

`pnpm --filter @lootern/web lint:verify` creates disposable source and
test fixtures, confirms the ESLint command fails for unsafe type assignments,
conditional Hooks, missing effect dependencies, missing image descriptions, and
duplicate classes, and removes the fixtures. It also verifies a valid component,
JavaScript configuration checks, and generated-output exclusions. Run the same
command locally after changing lint configuration. These checks need no provider
key or database. Static accessibility rules supplement keyboard and browser
checks; they do not establish that customized components are accessible.

## Behavior-test scope and dependencies

`pnpm --filter @lootern/web test` uses Vitest 5.0.5, jsdom 29.0.0, and React
Testing Library with user-event. It covers empty/blank input rejection, pending
controls, duplicate sends, successful answers, typed errors and manual retry,
malformed JSON/responses, and network errors. Every request has empty history;
answers render as literal text, including Markdown and HTML-like strings.
The test configuration reuses Vite plugins and aliases. Vitest 5 supports the
pinned Vite 8 and Node 22.22.0. jsdom 29 supports that Node version; jsdom 30.1.3
requires a newer Node release. Dependencies are pinned in the web manifest and
pnpm lockfile. Tests and setup files receive the existing type-aware lint checks.

## Knip scope and reviewed findings

[`knip.jsonc`](../../knip.jsonc) configures the root, API wrapper, and web
workspaces according to [Knip's workspace model](https://knip.dev/features/monorepos-and-workspaces).
Root JavaScript scripts are tooling entries. The API manifest owns uv task
wrappers and has no JavaScript source. Web project files cover TypeScript,
CSS, Node test scripts, and tooling configurations. Vite discovers the HTML
application entry and alias; Vitest discovers behavior tests and setup;
ESLint and Prettier plugins include their configurations and dependencies.
The Node `.test.mjs` checks are explicit entries. Build output and installed
dependencies are outside the project patterns.

The initial scan against `main` at `ea033eb` found:

| Finding | Reviewed change |
| --- | --- |
| Exported `ChatRequest` in `src/api.ts` | Keep the request type private; only `sendMessage` uses it. |
| Exported `ApiError` in `src/api.ts` | Remove the unused type. Error handling still checks response values at runtime. |
| Exported `buttonVariants` | Keep the variant function inside the Button module and remove its unused export. |
| Exported `ScrollBar` | Keep the internal component used by ScrollArea and remove its unused export. |

No dependencies or component files needed removal in that cleanup. Current
binary exceptions are `uv` in the root and API workspaces and `prettier` at
the root. uv is installed outside pnpm and owns Python dependencies; its
callers remain checked by the Python checks. The root generator invokes the
web-owned Prettier binary from `apps/web/`. Knip excludes generated declarations
in `src/generated/` and includes `tests/**/*.typecheck.ts` as compile-only
entries. The [type-generation design](chat-application.md#generated-frontend-types-and-validation)
defines their drift and type checks. There are no ignored JavaScript
dependencies or export findings.

The clean scan has no findings or configuration hints. The enforcement probe
creates disposable files in the real web workspace and checks that a helper
imported only by a Node test stays reachable. It also confirms nonzero status
for an orphan file, unused value/type exports, an undeclared package, and a
broken relative import. It removes its fixtures in `finally`. The pre-push
runner runs both Knip and this probe without caching.

## React Doctor assessment

The [scanner](https://github.com/millionco/react-doctor), pinned to 0.9.18,
runs with full scope, no cache, and verbose diagnostics. `--blocking none`
keeps diagnostic findings advisory without masking command or setup failures.
`--no-telemetry` disables the score API, share URL, and crash reporting.
`--no-supply-chain` omits the separate Socket.dev dependency service so this
command reviews local React source. No numeric score is requested or used as
an acceptance criterion.

The initial scan reported one warning, `only-export-components`, on
`buttonVariants`. That was a valid Fast Refresh concern and overlapped Knip's
unused-export finding. Making the helper private resolved both. The scan after
cleanup completed across all 18 supported web files with zero errors, zero
warnings, and no skipped checks in its JSON report. No React Doctor rule or
file suppressions were added. A temporary mixed component/value export also
confirmed that diagnostics remain visible with exit 0 in advisory mode and
exit 1 when explicitly run with `--blocking warning`; the fixture was removed.

React Doctor checks several areas already covered by the enforced Hooks and
JSX accessibility rules. The initial scan found no additional state, effect,
or accessibility problems and no false positives to retain. Its Fast Refresh
finding was useful, but one small proof of concept does not establish rule
accuracy across future chat, history, and rendering behavior. Keep it outside
the hook and CI for now. Review future findings with behavior tests and browser
evidence before choosing any blocking rules.

The maintenance cost includes a second analysis configuration model and a
larger development dependency graph, including native Oxlint/parser packages
and the scanner's own TypeScript 5 dependency. The app keeps TypeScript 6.
When upgrading either scanner, review the lockfile, rerun both scans and the
Knip probe, and reassess new diagnostics and overlap. A clean static scan does
not measure browser performance or replace interaction and accessibility tests.
