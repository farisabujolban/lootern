# Frontend checks, browser verification, and performance audits

The frontend analysis tools extend the repository workflow under
[ADR 007](../decisions/007-use-react-typescript-vite.md) and
[ADR 008](../decisions/008-use-pnpm-uv-turborepo.md). Knip runs in the local
pre-push suite. React Doctor is an explicit advisory scan. The root README owns
[hook setup and local-versus-CI coverage](../../README.md#git-hooks-and-commit-messages).

[ADR 012](../decisions/012-browser-accessibility-testing.md) adds Playwright and
axe as the browser/accessibility strategy. The
[browser verification](#browser-accessibility-and-performance-verification)
below also specifies Lighthouse performance audits. The local commands and
pre-push integration are implemented. The root README owns installation,
provisioning, command usage, report retention, and contributor responsibilities.

Use [component-test scope](#behavior-test-scope-and-dependencies) for component
tests, [browser setup](#built-application-and-test-isolation) for the built-page
test boundary, [accessibility checks](#browser-scenarios-and-accessibility-rules)
for required scenarios, and [performance measurements](#lighthouse-performance-measurements)
for Lighthouse conditions and limits.

## Reproduce the checks

Use Node 22.22.0 and pnpm 11.28.7. Install with
`pnpm install --frozen-lockfile`, then run from the repository root:

```sh
pnpm lint:oxlint
pnpm lint:oxlint:verify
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
minimum is 22.19.0 to cover Lighthouse 13's requirement; the verified version
remains 22.22.0. Neither command uses an unpinned download. The container's
final runtime remains Python plus built frontend assets.

## Type checking, lint, and formatting

Root `pnpm lint:oxlint` adds the vendored anti-slop generic rules at error
severity before the existing ESLint checks in `pnpm check`. It does not transfer
or disable ESLint rules. The root README owns commands, exclusions, provenance,
and the separate Oxlint versions used by this check and React Doctor.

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
malformed JSON/responses, and network errors. Empty/blank cases explicitly clear
the initial question before supplying their test value. Every request has empty
history; answers render as literal text, including Markdown and HTML-like strings.
The test configuration reuses Vite plugins and aliases. Vitest 5 supports the
pinned Vite 8 and Node 22.22.0. jsdom 29 supports that Node version; jsdom 30.1.3
requires a newer Node release. Dependencies are pinned in the web manifest and
pnpm lockfile. Tests and setup files receive the existing type-aware lint checks.

## Clarification verification

`Clarification.test.tsx` covers Questionnaire answer kinds, required fields,
selection bounds, explicit skips, literal content, invalidation, immutable recovery
payloads, server validation, stale/conflicting requests, cancellation, expiration,
bounded polling, HTTP retry hints, subsequent clarification, and reset fencing.
The installed Questionnaire primitive is exercised directly, including its
last-item Skip behavior. The API parser also consumes real backend HTTP bodies
in `test_clarification_graph.py` through the existing Node contract bridge.

`tests/browser/clarification.spec.ts` uses the built app and a deterministic
LangGraph model in `tests/browser_clarification.py`. It covers keyboard navigation,
focus, error announcements, pause/refresh, explicit submission, read-only skipped
answers, cancellation/reset, failed continuation, lost final responses, and final
text/table rendering. A fixture-owned admission slot forces acceptance followed by
dispatch rejection, then verifies the byte-identical retry after refresh. Desktop
and narrow projects run axe against error, filled, and completed states. No live
model, catalog, provider credential, or developer database is used. Existing chat,
editor, memory, table, and security browser scenarios remain in the full suite.

The [lifecycle contract](conversation-clarification.md#web-submission-and-recovery)
owns persistence and retry behavior; its rollout section owns deployment gating.

## Browser, accessibility, and performance verification

This section records the accepted contract for the implemented local checks.
The original documentation baseline is preserved here for comparison.
At [main revision 9288045](https://github.com/farisabujolban/lootern/tree/92880456c86deecc1629a4ce27119036e2c543f6),
the [web manifest](../../apps/web/package.json) contains Vitest but no Playwright
or axe integration. The [push runner](../../scripts/check_push.sh) builds the
application and checks its image over HTTP. The
[CI workflow](../../.github/workflows/python-quality.yaml) runs Python checks
and backend unit tests, without Node or browser checks. That documentation
baseline included no Lighthouse measurements or numeric performance budget. Current commands collect reports without numeric budgets.

Browser verification catches interaction and rendered-accessibility regressions;
Lighthouse collects frontend performance measurements. The existing component,
backend, database, and image tests remain active.
All new checks run locally in pre-push to preserve GitHub Actions allowance.
This implementation adds no GitHub Actions job or workflow for these tools.
This increment does not implement future history, reset, Markdown rendering,
Enter-to-send behavior, live-provider benchmarks, load testing, or a browser
support policy. The [chat design](chat-application.md#react-and-shadcnui-interface)
distinguishes today's UI from those planned capabilities.

| Check | Responsibility | Evidence it cannot supply |
| --- | --- | --- |
| Vitest and React Testing Library | Focused component behavior and response handling in jsdom | Actual browser rendering or rendered contrast |
| Playwright Test in local pre-push | Built-page interactions, focus, keyboard operation, and browser-to-API flow | Live provider, database, or agent-tool correctness with a substitute service |
| `@axe-core/playwright` | Automated rules against each selected rendered state | Complete accessibility or screen-reader usability |
| Lighthouse through a local CLI | Repeatable lab performance reports during pre-push for the built initial page | Chat-answer latency, concurrent capacity, or real-user Core Web Vitals |

### Built application and test isolation

Use the built Vite assets served by FastAPI, rather than Vite's development
server, for the repeatable browser and performance commands. This exercises
the delivery boundary in [ADR 010](../decisions/010-containerize-built-application.md).
Retain the separate production-image checks; a local test server does not
prove container packaging or production startup configuration.

Add a test-only Python application factory under `tests/` that reuses
[`create_app`](../../apps/api/app/main.py) with `require_web_assets=True`, the
fresh build directory, explicit admission settings, and an injected synthetic
answer service. Injection prevents lifespan from loading provider/database
settings, but it does not by itself prevent every configuration read. Today,
importing `app.main` also constructs its module-level application, whose
[`AdmissionSettings`](../../apps/api/app/admission.py) reads the root `.env`.
Move the reusable factory into a module without application construction at
import time, while retaining `app.main:app` and its existing production settings
behavior. The test factory imports that reusable module and constructs admission
settings with dotenv disabled and explicit values in a sanitized environment.
The test-only `BrowserAdmissionSettings` subclass sets `env_file=None`, the
class-level equivalent of `_env_file=None`, because Pydantic's generated typed
constructor omits the runtime-only `_env_file` keyword.
Verify that importing and starting the fixture reads no developer configuration.
Do not introduce a production environment switch or public endpoint for selecting
fake answers. Test helpers remain outside the production image.

A runner builds the web app, starts this server on loopback, waits for
`/health` to return ready, then starts the browser checks. It fails promptly
on missing assets, startup failure, readiness timeout, or port collision; it
must not attach to an unrelated server. Every exit path, including interruption,
terminates only the runner's child processes and preserves diagnostics.
Use explicit finite startup and test timeouts in the checked-in configuration.

For a successful scenario, Playwright opens `/` and waits for the labeled question
field to contain the initial question. Test both submitting that question unchanged
and replacing its value with a synthetic question before submitting. Replace the
whole value with `fill()` rather than appending to the initial text. The request
reaches the normal FastAPI chat route, which calls the injected service and returns
the existing typed envelope. The test
waits for the answer and limitation note before asserting behavior and scanning
the page. Pending fixtures hold a response until the test observes the disabled
controls; error fixtures raise the existing application error type. Fixture
controls belong only to the test process. Prefer explicit readiness signals
over arbitrary sleeps.

Each test gets a fresh browser context and deterministic synthetic content.
Reset service and admission state between scenarios so shared rate budgets
cannot cause unrelated failures. Start with one worker and Chromium, at a
desktop viewport and a narrow viewport. Emulation does not establish physical
mobile-device coverage. Record exact viewport values in configuration; add
Firefox/WebKit when a compatibility requirement justifies their cost.

Use the real local API for the main success/error flow. Browser interception
may cover malformed responses and network failures that the normal service
does not generate. Name those cases as browser-client tests, and fail unexpected
external requests. Neither type may contact an AI provider or PostgreSQL, load
developer `.env` settings, or reset a database.

### Browser scenarios and accessibility rules

Use role and accessible-name locators. Preserve native textarea newline behavior;
do not make this increment silently implement the future Enter-to-send contract.
Keep explicit keyboard/focus assertions alongside axe, because scanning alone
does not prove usable interaction.

[App.tsx](../../apps/web/src/App.tsx) initializes `message` through `useState`
to `What tables and columns are available?`. This is the textarea's controlled
value, not a placeholder. On a fresh page, assert that value, the enabled
`Ask Lootern` button, and the absence of an automatic chat request. The
[form](../../apps/web/src/components/chat/question-form.tsx) disables submission
when the value is blank or a request is pending.

Empty and whitespace-only scenarios must therefore establish their own state.
Clear the labeled textbox for the empty case; replace its value with spaces for
the whitespace-only case. Assert each resulting value, the disabled send button,
and no chat request. Restore valid text and verify that the button becomes enabled
again. A fresh browser context isolates tests, but does not make the initialized
textbox empty. Do not change or mock the React initializer to prepare these cases.

| Scenario | Required browser evidence | Axe scan state |
| --- | --- | --- |
| Initial page | Textbox contains the default question, send is enabled, scope explanation is visible, and no chat request occurs automatically | Initial page with the default question |
| Default and replacement question | Submit the default unchanged in one case; replace the whole value in another. Each sends exactly the expected question once, without appending to the default. | Resulting answer page |
| Empty and whitespace-only question | Explicitly clear or replace the initial value; verify the resulting value, disabled send, and no chat request. Valid replacement text re-enables send. | Each explicitly prepared blank-input state |
| Pending request | Question/send controls disabled, progress visible, and no duplicate request | Pending page while the fixture holds the response |
| Successful answer | Literal answer and limitation note visible; controls enabled again | Answer page, including a long-answer fixture |
| Failed request and resubmission | Alert visible, question retained, and resubmission works without a separate retry control | Error page and recovered answer |
| Keyboard and narrow layout | Tab order permits submission, textarea accepts newlines, focus remains usable after completion, and content fits the narrow viewport | Corresponding rendered states at the narrow viewport |

Run the pinned axe version's default enabled rules on the whole application
page in each specified state, after waiting for that state. This includes
applicable contrast checks. Assert no reported violations; retain `incomplete`
results for manual review. The implementation must document any scan scope or
rule change. Do not silently discard minor findings or broadly exclude the
chat container. Fix initial findings before enabling the blocking check; any
necessary exception must name its rule, affected target/state, reason, and
linked follow-up, and keep unrelated checks active.

[Playwright's accessibility guidance](https://playwright.dev/docs/accessibility-testing)
explains state-specific scans and their limits. Passing default rules is not
a claim of WCAG conformance. Supplement automation with manual keyboard and
screen-reader checks for labels, announcements, focus recovery, and long-answer
scrolling. Record the browser, assistive technology, tested states, and remaining
gaps in implementation PR evidence rather than claiming those checks occurred.

### Lighthouse performance measurements

Run Lighthouse locally as part of `pnpm verify:push` to preserve the project's
GitHub Actions allowance on its free plan. Lighthouse adds no pull-request job,
manual-dispatch workflow, or hosted report upload. The existing CI workflow is
not the performance runner.

Use a pinned `@lhci/cli` development dependency for repeatable Lighthouse
collection and local reports. Although the package is named Lighthouse CI,
its CLI runs on the contributor's machine without GitHub Actions or a hosted
Lighthouse server. It adds repeated collection and a route to later budget
assertions beyond a one-off DevTools run. DevTools audits remain useful
for investigation. Detailed browser traces are better for explaining a specific
slow interaction, but require a separate interpretation workflow rather than
the selected repeatable page-audit reports. Reassess measurement tools if remote
locations or externally hosted delivery become requirements.

Audit `/` in its normal initial state with the prefilled question, without
clearing the field or submitting, using the same built FastAPI test server with
synthetic services. Select only the performance category for this command;
axe remains responsible for automated accessibility checks. A normal navigation
audit measures initial-page behavior, not time to an agent answer. If answer
latency becomes a requirement, measure submission-to-result separately and
distinguish synthetic-service timing from live-provider timing.

Configure separate mobile and desktop profiles, each with three fresh-profile
runs. Use fixed Lighthouse/Chrome versions, viewport, CPU/network settings,
locale, and cold-cache behavior. Keep the same runner class for comparisons,
run audits sequentially, and avoid competing builds or test workloads. Record
the commit, build, versions, profile settings, and individual reports, with the
median for each metric. Keep baselines specific to the contributor's machine
and profile; do not treat measurements from different hardware as equivalent
or combine mobile and desktop results into one baseline.

Retain the performance score and raw measurements, including First Contentful
Paint, Largest Contentful Paint, Total Blocking Time, and Cumulative Layout
Shift. These are lab observations; they do not establish real-user Interaction
to Next Paint or field Core Web Vitals. Lighthouse's
[variability guidance](https://github.com/GoogleChrome/lighthouse/blob/main/docs/variability.md)
supports repeated collection. Its [CLI configuration](https://github.com/GoogleChrome/lighthouse-ci/blob/main/docs/configuration.md)
defines collection, reports, and assertions.

Initially report performance without a numeric pass/fail budget. Collection
errors, a missing report, or an unreachable page must fail the command and
stop the local pre-push suite. Numeric scores initially remain advisory.
Choose metric/resource budgets only after comparable baseline runs establish
normal variation and teammates agree on a target. Summarize baseline evidence
and rationale in the PR for that configuration change and retain full reports
locally. No score threshold or measured performance improvement is implied here.

### Tool ownership, execution, and diagnostic output

Add exact development versions of `@playwright/test` and `@axe-core/playwright`
to the web workspace, and `@lhci/cli` to the root tooling workspace, with pnpm's
lockfile. Verify compatibility with the repository's Node version and supported
macOS, Linux, and WSL 2 environments before selecting versions. Install the
browser matching Playwright's version and provision a compatible Chrome for
Lighthouse explicitly. Do not assume a Playwright browser executable works
unchanged with Lighthouse. Keep browser binaries outside the application image.

Put Playwright configuration in `apps/web/playwright.config.ts` and browser
specifications in `apps/web/tests/browser/` using `.spec.ts` names. Keep Vitest's
`.test.ts`/`.test.tsx` discovery separate. Include new test/configuration files
in TypeScript, ESLint, Prettier, and Knip checks, including reachable helpers.
Root orchestration owns the Python test server and Lighthouse configuration.
Keep every browser/server/audit task uncached and sequence its fresh build
explicitly; a task-cache hit must not replace a browser run.

The following root commands implement these interfaces:

| Root task | Completion and failure behavior |
| --- | --- |
| `test:browser` | Local standalone entry point for the same Playwright/axe checks used by pre-push. Builds and owns the test server and exits nonzero for any scenario or scan failure. |
| `test:performance` | Local standalone entry point for the same Lighthouse collection used by pre-push. Builds and owns the test server, collects both profiles, and fails on collection/setup errors; scores initially remain advisory. |

Write Playwright reports/traces to `apps/web/playwright-report/` and
`apps/web/test-results/`, and Lighthouse reports to `artifacts/lighthouse/`.
Ignore those generated directories in Git and exclude them from the Docker
context. Keep axe JSON as test attachments and capture Playwright traces and
screenshots on failure. Use synthetic prompts and responses because traces
can include DOM and network content. Keep all reports locally, with commit and
machine/profile metadata for comparison. No runner uploads reports to GitHub
Actions artifacts, a Lighthouse server, or public storage. Keep diagnostic
artifact handling separate from test exit status.

### Validation, delivery, and maintenance

Implement the fixtures and command interfaces first, then add the browser/axe
scenarios and performance collection. Update the root README with installation,
browser provisioning, commands, reports, and the actual local-versus-CI coverage
only after verifying them. The implementation adds local hooks and tools,
while preserving the existing CI job and branch-protection boundary.

Run browser/axe checks and Lighthouse collection
in local `pnpm verify:push`, after the fresh web build and before production-image
checks. Build once in that suite, then invoke the underlying browser and
performance runners sequentially against those assets. Standalone commands
still build their own assets. Keep collection uncached and stop the push on
setup, browser/axe, or Lighthouse collection failures. Later performance budgets
belong in this same local workflow after baseline stability is established.

The new checks use local compute and add time to each push rather than consume
GitHub Actions allowance. The synthetic server needs no Docker, provider
credentials, or database; the existing full push suite still requires Docker
for its other checks. Keep the existing Python CI workflow unchanged, with no
new browser, axe, or Lighthouse job, dispatch trigger, or artifact upload.
Local hooks can be bypassed and do not run for GitHub edits or bot pushes;
contributors must check out those branches and run the local suite before
merging, following the root README. Passing local checks does not establish
remote merge enforcement, which remains under
[#44](https://github.com/farisabujolban/lootern/issues/44).

| Requirement | Acceptance evidence for the implementation |
| --- | --- |
| Reproducible and isolated execution | Locked fresh-checkout setup, browser provisioning, ready built server, and successful scenarios with provider/database access unavailable. |
| Useful interaction and accessibility failures | Temporarily break a send interaction and introduce a known detectable accessibility violation in disposable fixtures; require nonzero results naming each fault, then remove the fixtures. |
| Reliable lifecycle | Missing build, occupied port, server failure, and interrupted run produce clear failures and leave no owned server running. |
| Local performance enforcement and reporting | Pre-push invokes both Lighthouse profiles and produces three reports per profile with recorded settings. Missing Chrome/server/report fails the push; numeric scores do not block the initial baseline. No Lighthouse GitHub Actions job or upload is added. |
| Existing checks remain effective | Component/API tests, source checks, Knip, and the applicable existing verification suite still pass; the factory refactor preserves production startup and admission behavior, and browser specs are discovered only by Playwright. |
| Local browser enforcement and safe artifacts | Pre-push runs Playwright/axe and fails on a broken scenario or accessibility violation. Reports contain synthetic content, remain local and untracked, survive failures, and do not enter production images. No new GitHub Actions workflow or upload is added. |

Keep Playwright retries disabled initially so failures stay visible; diagnose
flaky readiness, state, or timing rather than masking it with automatic retries.
When changing tool/browser versions, rerun scenarios and collect a new comparable
performance baseline. Contributors changing UI states maintain the corresponding
fixtures and scans; the implementation PR must identify who maintains the local
runners and who performs the manual accessibility checks.

Rollback removes the new runner integration and development dependencies without
changing application data or serving behavior. Keep the previous tests active
and report the lost browser/performance coverage. The root README records exact
tool/browser versions, viewports, timeouts, report retention, and contributor responsibilities. Numeric budgets remain deferred
until comparable baseline evidence and an agreed target exist. Manual
screen-reader verification remains required for UI changes; automated results
do not imply that it has occurred.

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
binary exceptions are `uv` in the root and API workspaces. uv is installed
outside pnpm and owns Python dependencies; its callers remain checked by the
Python checks. Root tooling owns pinned ESLint and Prettier dependencies for
Lighthouse scripts/configuration, checked by `pnpm browser:check` as part of
`pnpm check`. The API generator still invokes web-owned Prettier from `apps/web/`. Knip
excludes generated declarations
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
finding was useful, but one small application does not establish rule
accuracy across future chat, history, and rendering behavior. Keep it outside
the hook and CI for now. Review future findings with behavior tests and browser
evidence before choosing any blocking rules.

The maintenance cost includes a second analysis configuration model and a
larger development dependency graph, including native Oxlint/parser packages
and the scanner's own TypeScript 5 dependency. The app keeps TypeScript 6.
When upgrading either scanner, review the lockfile, rerun both scans and the
Knip probe, and reassess new diagnostics and overlap. A clean static scan does
not measure browser performance or replace interaction and accessibility tests.

## Local editor verification

The reusable editor uses real CodeMirror views in jsdom. `grammar.test.ts`
injects deferred analyzers to exercise stale actions/results after edits,
identical-text returns, clears, disablement, parser/rule/dialect changes, and
unmount. It verifies localized correction undo/redo, dictionary/Ignore without
text changes, restart/isolation, code exclusions, and UTF-16 limits.
`harper-client.test.ts` tests malformed messages, identity mismatches, crashes,
message errors, disposal, and setup/analysis deadlines. `text-input.test.tsx`
checks React echoes, mode/history/selection preservation, invalid external
values, and synthetic composition with deferred external replacement. These
composition events do not establish native IME correctness.

The existing browser runner builds the normal production app and a separate
`test-editor-dist` fixture. Only the synthetic test server serves the extra
editor route. Production builds/images omit that fixture. Knip explicitly
tracks its entry points. The fixture mounts independent generic inputs and
configures JavaScript, Markdown, and a failed language load without adding
controls to Lootern.

Browser suites run actual contenteditable keyboard input, newlines, limits,
submission/pending/error/retry, conversation scrolling, correction undo/redo,
real Harper grammar/spelling, dictionary/Ignore, reload/restart, Markdown prose
around configured/unknown fences, code-mode worker suppression, and instance
isolation. Browser-context routing blocks external requests, including worker
requests. Real assets run under FastAPI's enforced CSP. The narrow Chromium
project explicitly sets `hasTouch` and `isMobile`; its review test uses an
emulated tap. Axe scans review, unavailable, and existing chat states. The
standard lint panel failed nested-interactive and contrast checks; the generic
review reuses its diagnostic actions and avoids listbox options with buttons.

Keep manual screen-reader, real IME near the limit, and physical-device testing
separate from axe, synthetic composition, and touch emulation. These automated
checks do not establish those manual results. Setup and verification commands
remain in the root and [web README](../../apps/web/README.md).
