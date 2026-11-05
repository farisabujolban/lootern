# Web application and reusable text input

Use the root [application setup](../../README.md#application-setup) with pnpm
11.28.7 and Node 22.23.4. `pnpm install --frozen-lockfile` installs the pinned
editor packages. No Harper server, account, CDN, or model configuration is needed.
The existing chat service still needs its configured backend/provider.

## Reuse

Import `TextInput` from `@/components/ui/text-input`. It edits a controlled string
and requires `aria-label` or `aria-labelledby`. Contenteditable cannot use a
native `label[for]`; put an ID on visible label text and pass `aria-labelledby`.
`aria-describedby`, `id`, placeholder, required, and disabled reach the editable
textbox. Hosts can pass `aria-invalid` for their validation errors. `required` supplies ARIA semantics; a host form must also reject blank
and over-limit values. Invalid external values remain visible with `aria-invalid`.

```tsx
<TextInput aria-label="Notes" value={text} onChange={setText} />
<TextInput
    aria-label="Question"
    value={text}
    onChange={setText}
    maxLength={4000}
    grammar={{ enabled, onEnabledChange: setEnabled }}
/>
```

Omitted mode means plain text. Omitted grammar means no worker. Grammar requires
an explicit `enabled` setting. Providing `onEnabledChange` displays a checkbox
for hosts that need a toggle. Lootern always enables grammar and shows no checkbox. Defaults are a 400 ms debounce,
American English, Harper's default rules, and `allowDictionaryAdd: true`. Optional
`dialect` uses Harper's `Dialect` values and `rules` uses its `LintConfig` record.
Use stable mode/settings objects where possible to avoid unnecessary syntax
reconfiguration. Settings changes preserve text, selection, and history.

Code mode accepts a CodeMirror `LanguageSupport` or lazy `LanguageDescription`.
Only its parser is installed; completion, indentation shortcuts, and other
support extensions are omitted. It always disables grammar, even when enabled
in the supplied settings.

```tsx
import { LanguageDescription } from '@codemirror/language'

const javascript = LanguageDescription.of({
    name: 'JavaScript',
    alias: ['js'],
    load: () => import('@codemirror/lang-javascript').then(m => m.javascript()),
})
const codeMode = { kind: 'code' as const, language: javascript }
const markdownMode = { kind: 'markdown' as const, codeLanguages: [javascript] }

<TextInput aria-label="Code" value={text} onChange={setText} mode={codeMode} />
<TextInput aria-label="Markdown source" value={text} onChange={setText}
    mode={markdownMode} grammar={{ enabled, onEnabledChange: setEnabled }} />
```

The browser-only fixture installs `@codemirror/lang-javascript` 6.2.5. Add and pin
any other host language with pnpm before importing it. Lazy imports must use
literal application module paths. Fence labels match configured names/aliases
exactly, case-insensitively; they never become module URLs. Unknown or failed
languages remain editable without highlighting and remain excluded from grammar.
Lootern itself uses plain mode and configures no fenced-code languages. Markdown
support loads as a separate chunk when requested. Its upstream package includes
HTML/CSS/JavaScript parser dependencies; that does not enable those fence labels
without the host allowlist. There is no rendered HTML, preview, or executable code.

Harper checks the complete original Markdown source. CodeMirror also excludes
fenced, indented, inline code, and HTML ranges from diagnostics/actions. Tests
cover unknown, incomplete, longer, tilde/backtick, list, and quote fences. In the
selected Harper release, a direct engine probe also excluded HTML and image alt
text, checked link labels without checking destinations, and checked table cells.
Do not promise that every Markdown context receives prose analysis.

## Editing and grammar controls

Enter and Shift+Enter insert literal newlines. Tab leaves the editor. There are
no gutters, line numbers, completion, automatic brackets, formatting, or code
indentation shortcuts. Undo/redo use normal platform bindings. React echoes
cause no document replacement. An external empty replacement resets draft
history so Undo cannot restore a successfully sent question; failed sends retain
it. Limits count UTF-16 units by default. `maxLengthUnit="codePoint"` counts Unicode
characters for hosts such as clarification questionnaires whose server contract
uses that unit. Editing, composition, and grammar corrections share this setting.
Oversized insertions preserve existing text and
clip only the inserted part without splitting a surrogate pair. Composition is
normalized after commit; external replacements wait until composition ends.
Native IME testing is still required for each supported browser/input method.

Ctrl/Cmd+Shift+M or the Grammar button opens review. F8/Shift+F8 navigate findings.
Tab reaches real action buttons; Enter/Space activates them. Escape or Close
returns focus to the input. Review has a capped, independent scrollbar and uses
the same official diagnostic actions as hover explanations. All corrections
require a fresh check after any edit, even an edit elsewhere. One Undo reverses
one correction. Oversized corrections are rejected without changing the text.

Ignore dismisses Harper's context-sensitive finding. Add to dictionary is
available only for a spelling finding containing one valid word. It uses that
exact original word and rechecks the whole draft. Neither action changes text or
undo history. Words and ignored contexts are per-input memory, survive worker
restarts/dialect changes, and reset on destruction or reload. Grammar enablement
is host-owned; Lootern keeps it enabled. No draft/analysis/dictionary is
persisted by the grammar infrastructure or added to the chat payload. The questionnaire
host persists answer text through its existing same-tab draft recovery. Harper currently checks English; game
names and domain terms may be flagged.

Disable clears findings and terminates the worker. Re-enable checks the current
draft using retained session words/ignores. Setup and operations have 10/5-second
deadlines. Failure exposes Retry without interrupting input or sending. There is
no restart loop. Grammar is local; model-backed chat is still a network service.

## Grammar failure diagnostics

Worker operation failures log the operation name and original exception to the
browser console, preserving its stack. The request, draft, and dictionary are
not included as log context. No remote error reporting is installed.
Production builds include JavaScript source maps for the app and grammar worker.

For a failure on the built app, open Chrome DevTools, enable Preserve log in the
Console, and click Retry. Expand the `[grammar worker] setup failed` or other
operation entry to inspect the error and mapped stack. For an interactive trace,
use Sources and enable Pause on caught exceptions before retrying. Check the
worker thread when inspecting grammar code. Debugger pauses can exceed the
worker deadline; resume and retry after debugging.

Rebuild and restart the app using the root application setup after source changes.
A browser refresh alone does not rebuild the Docker image.

## Styling and CSP

`className` and `style` target the wrapper. Override `--text-input-min-height`,
`--text-input-max-height`, and `--text-input-padding` to change its dimensions.
Defaults are 80 px, 144 px, and `12px 16px`, with inherited font and 26 px line
height. Optional token colors use `--text-input-keyword`, `--text-input-string`,
`--text-input-number`, `--text-input-comment`, and `--text-input-link`; defaults
fit the dark application. `.cm-content`, `.cm-scroller`, `[data-grammar-controls]`, and
`[data-grammar-review]` are styling hooks. `grammarControlsContainer` optionally
portals controls into a host footer; Lootern uses this to preserve composer height
and send-button placement. Controls otherwise appear below the input.

Pass `cspNonce` for generated CodeMirror styles, or provide the application's
`meta[name="csp-nonce"]`, which is read at mount. Authorize that nonce in
`style-src`. The host page needs `worker-src 'self'`; the separately served
worker entry needs `script-src 'self' 'wasm-unsafe-eval'`. Lootern's asset handler
limits that permission to successful emitted worker-entry responses and their
304 cache revalidation responses. Keep the
document's script policy unchanged. The WASM binary and worker chunks are local
assets. Lint underlines use CSS text-decoration instead of SVG data URLs.

## Versions and verification

Tested packages are Harper 3.0.0, CodeMirror state 6.7.6, view 6.43.15, commands
6.11.1, lint 6.9.7, language 6.13.1, and Markdown 6.5.2, with Lezer highlight 1.2.5 and Vite 8.3.4. The
published Harper package exposes UTF-16 lint spans; no extra conversion is used.
Its `Lint` declaration is not a runtime export, so the worker retains the last
bounded set of lint objects for Ignore. Ignored-state exports use Harper's own
format rather than an assumed JSON array.

From the repository root:

```sh
pnpm --filter @lootern/web check
pnpm --filter @lootern/web test
pnpm --filter @lootern/web build
pnpm knip
uv run --locked pytest tests/test_browser_security.py tests/test_browser_checks.py
pnpm test:browser
pnpm test:performance
pnpm test:image
```

The browser command builds a separate generic editor fixture and serves it only
through the synthetic test server. It blocks external browser/worker requests,
uses synthetic chat responses, and does not access developer databases/providers.
The narrow project emulates mobile/touch. Unit composition events are synthetic.
Axe, keyboard automation, emulated touch, native IME, physical devices, and manual
screen readers are separate evidence. See the [frontend design](../../docs/design/frontend-analysis.md#local-editor-verification).

The installed archive notices are preserved in
[editor-dependencies.txt](../../docs/notices/editor-dependencies.txt). Vite emits
them at `/assets/editor-dependencies.txt`; the runtime image also carries them at
`/usr/share/licenses/lootern/editor-dependencies.txt`.
