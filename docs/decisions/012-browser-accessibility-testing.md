# ADR 012: Use Playwright and axe for browser and accessibility testing

Related decisions: [007, frontend](007-use-react-typescript-vite.md),
[008, repository tooling](008-use-pnpm-uv-turborepo.md), and
[010, built application](010-containerize-built-application.md).
Implementation design: [Frontend verification](../design/frontend-analysis.md#planned-browser-accessibility-and-performance-verification).

## Context and decision drivers

Lootern's chat uses React, TypeScript, and locally maintained shadcn/ui controls.
The existing Vitest and React Testing Library suite checks component behavior
in jsdom. ESLint checks selected JSX accessibility rules. Built-image checks
request HTML, assets, and API responses over HTTP, but do not execute the page
in a browser. These checks leave browser rendering, keyboard interaction, and
the accessibility of the assembled page without repeatable browser coverage.

The [baseline at 9288045](https://github.com/farisabujolban/lootern/tree/92880456c86deecc1629a4ce27119036e2c543f6)
contains these existing checks and no Playwright, axe integration, or Lighthouse
runner. This decision establishes the browser testing approach; it does not
establish that the new checks have been implemented or passed.

The team needs reproducible checks for the initial chat, pending request,
answer, and error states. Tests should use the existing TypeScript workflow,
exercise actual browser rendering, and avoid live AI calls or developer data.
Accessibility scans should share the interaction suite's page setup rather
than maintain a second set of state fixtures. Run the new checks in local
pre-push to preserve GitHub Actions allowance on the project's free plan.
This is a maintained verification strategy affecting usability and accessibility,
beyond installing a package.

## Decision and rationale

Use **Playwright Test with `@axe-core/playwright`** for browser interaction and
automated accessibility verification. Retain Vitest for component behavior and
the existing API, database, and production-image checks for their own boundaries.

[Playwright Test](https://playwright.dev/docs/intro) supplies a TypeScript test
runner, browser isolation, assertions, and failure reports. It supports Chromium,
Firefox, and WebKit. The implementation design starts with Chromium to limit
installation and execution costs; that initial test target is not a claim of
browser support for every engine or device.

[`@axe-core/playwright`](https://playwright.dev/docs/accessibility-testing)
runs axe against the rendered page after the test reaches the intended state.
This lets interaction assertions and accessibility scans use the same synthetic
responses and actual application styles. Keep keyboard and focus assertions
explicit, and retain manual assistive-technology checks. An empty axe violation
list does not prove complete accessibility or WCAG conformance.

The browser driver and axe integration share fixtures, execution, and failure
reporting, so this record keeps their rationale together. Lighthouse is also
selected for local pre-push performance audits to preserve the project's
GitHub Actions allowance, with its measurement workflow and local
alternatives in the [frontend design](../design/frontend-analysis.md#lighthouse-performance-measurements).
It has an independent measurement lifecycle and can change without replacing
this browser/accessibility decision. It does not replace state-specific axe scans.

## Alternatives and rationale

| Browser approach | When it would fit | Tradeoff for this project |
| --- | --- | --- |
| Existing Vitest suite and manual browser checks | The team cannot maintain browser automation | Least setup, but actual rendering and browser regressions remain dependent on manual repetition. |
| [Cypress](https://docs.cypress.io/app/core-concepts/testing-types) | Teammates prefer its interactive workflow or want browser component tests | Credible end-to-end coverage; component tests overlap existing Vitest coverage. No established Cypress suite or team preference outweighs Playwright's integrated runner here. |
| [Selenium WebDriver](https://www.selenium.dev/documentation/webdriver/) | Existing WebDriver infrastructure or a preference for Python browser tests | Supports browser automation, but requires choosing the surrounding runner and reporting approach. Lootern already owns frontend checks in TypeScript. |
| [Puppeteer](https://pptr.dev/) | Focused Chrome/Firefox automation scripts | Supplies browser automation; Playwright bundles more of the regression-test workflow we need. |

No comparative speed or reliability benchmark was obtained. The choice follows
integration and maintenance needs, rather than a claim that the alternatives
cannot test this application.

| Accessibility approach | When it would fit | Tradeoff for this project |
| --- | --- | --- |
| [Pa11y with HTML_CodeSniffer](https://github.com/pa11y/pa11y#runners) | A separately managed URL audit or a different rule engine | Viable automation, but duplicates state setup when interaction tests already prepare the chat. Pa11y with its axe runner changes the execution workflow, not the underlying engine. |
| [IBM Equal Access](https://github.com/IBMa/equal-access) | Its rule coverage, reports, or team experience better match requirements | Can integrate with Playwright. No project requirement currently favors that engine over axe's documented Playwright integration. |
| [`jest-axe`](https://github.com/NickColley/jest-axe) in component tests | Many controls need isolated accessibility feedback | Uses the same axe engine, but jsdom cannot perform its color-contrast checks. Additional component integration does not replace the assembled browser page. |
| Lighthouse accessibility audits alone | Occasional page-level audit reports | Useful supplementary reports, but a separate audit workflow would still need to reach each chat state. Keep the selected Lighthouse use focused on performance. |

## Consequences and revisit conditions

The suite adds repeatable checks across browser interactions and rendered
accessibility, with diagnostic artifacts. The accepted costs are browser
downloads, another test configuration, synthetic service fixtures, and additional
local pre-push execution time. The new checks add no GitHub Actions jobs or
report uploads. Browser and tool versions require coordinated
maintenance. Reports and traces must use synthetic content and stay outside
tracked source and production images.

Tests using a deterministic service verify browser-to-FastAPI integration but
not the model, agent tools, or PostgreSQL. Browser request interception narrows
coverage further and must be identified in the results. Performance audits do
not establish AI-response latency or behavior under concurrent load.

The design owns scenarios, failure handling, initial enforcement, and delivery.
Remote merge enforcement remains separate under
[#44](https://github.com/farisabujolban/lootern/issues/44).
Revisit the approach if browser maintenance exceeds its value, required engines
cannot run reliably in supported environments, or another accessibility engine
meets a concrete unmet requirement. Extend the browser matrix when compatibility
requirements justify it. Preserve this rationale in a successor ADR if the
maintained browser/accessibility strategy changes.
