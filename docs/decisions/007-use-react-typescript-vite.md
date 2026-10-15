# ADR 007: Use React, TypeScript, Vite, and shadcn/ui for the chat frontend

**Related issue:** [#41](https://github.com/farisabujolban/lootern/issues/41)

**Related decisions:** [ADR 006: FastAPI backend](006-use-fastapi.md),
[ADR 005: LangChain agent](005-use-langchain.md), and
[ADR 008: Repository tooling](008-use-pnpm-uv-turborepo.md)

## Context and decision drivers

Lootern needs a browser interface for the
[proposal's natural-language questions](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#application-and-users).
The chosen interface is a single chat page with message input, conversation
display, pending-request feedback, and readable answers and errors. Game
search and analysis occur through the agent rather than separate browsing
pages.

The interface needs reusable components for messages, input, and request
feedback, with explicit types for the data exchanged with the backend.
It should remain a small browser application with a straightforward build
and clear boundaries between display state and agent execution.
ADR 006 selects FastAPI for the Python backend, so the current scope does
not need a second framework to provide application server logic or render
search-indexable public pages.

## Decision and rationale

Use **React with TypeScript, developed and built with Vite, with selected
shadcn/ui components**, for one browser-rendered chat page. These choices
share the frontend's component, development, and delivery lifecycle.

React manages the interface components and state for messages, input, and
request progress. [TypeScript](https://react.dev/learn/typescript) expresses
component and message types and helps catch mistakes during development.
The frontend calls `POST /api/chat` on the FastAPI backend; agent execution,
LLM credentials, database queries, and database credentials remain in Python.

[Vite](https://vite.dev/guide/) provides the frontend development server and
build tooling. React's [application setup guidance](https://react.dev/learn/build-a-react-app-from-scratch)
includes a React and TypeScript setup using Vite. This supplies the selected
browser application without adopting Next.js's server-side application model.

Use [shadcn/ui](https://ui.shadcn.com/docs) for common controls and feedback
components, with its [Vite integration](https://ui.shadcn.com/docs/installation/vite)
and Tailwind CSS setup. Add only components needed by the chat, initially
Button, Textarea, ScrollArea, and Alert. Keep their source in the frontend's
`src/components/ui/` directory and build application-specific messages and
conversation behavior in `src/components/chat/`.

shadcn/ui supplies component source that the project can customize rather
than an opaque set of hosted widgets. It still introduces component and
styling dependencies. Source ownership supports consistent controls and
layout changes, while making the project responsible for reviewing updates
and preserving accessibility after customization.

During development, use Vite's
[API proxy](https://vite.dev/config/server-options.html#server-proxy)
to forward `/api` requests to FastAPI. For the built application, generate
[static frontend assets](https://vite.dev/guide/build.html) and serve them
with FastAPI as defined in ADR 006. Node.js is needed for frontend development
and builds; serving those built files does not require a separate Node.js
application server.

Keep the API contract independent of component structure. The frontend owns
display state; the backend and agent own database behavior and answer
generation. Conversation context exchanged with the backend still needs an
explicit contract rather than an assumption that visible messages constitute
validated agent history.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| Plain HTML, CSS, and JavaScript | The smallest frontend setup for one chat page | It can satisfy the functional requirements with fewer dependencies. React and TypeScript provide a consistent component and type structure for managing conversation and request state. |
| [Next.js with React](https://nextjs.org/docs/app/getting-started/server-and-client-components) | Server-rendered pages, richer routing, or frontend server functionality | Those capabilities are not current requirements; FastAPI supplies the backend. Its extra conventions do not resolve a present chat-interface need. |
| [Streamlit](https://docs.streamlit.io/develop/api-reference/chat) | A Python-only chat UI with ready-made widgets | Reduces interface setup. React provides direct control over browser components and state; using Streamlit with the FastAPI backend would still require API integration. |

For the selected React interface, entirely custom controls would reduce
component dependencies but require more control styling and interaction
work. A packaged UI library would centralize upstream updates, while
shadcn/ui permits direct component changes. The decision accepts local
component maintenance and Tailwind configuration in exchange for that control.

The choice accepts more frontend setup than plain JavaScript or Streamlit
in exchange for component-based state management, explicit types, and control
over the chat layout and interactions. It does not establish that React is
necessary for chat, that Vite guarantees better performance, or that Next.js
is unsuitable for small applications.

## Consequences and boundaries

The frontend has reusable components and explicit types, with static output
that the Python server can deliver. The accepted cost is an additional
JavaScript toolchain, frontend dependency maintenance, a build step, and
integration testing across the browser/API boundary. Vite's development
server and FastAPI both run during development.

TypeScript types do not validate network responses at runtime or replace
backend validation. The implementation must handle failed requests, avoid
duplicate sends while a request is pending, and present answers and database
coverage limitations clearly. Keyboard use, readable spacing, and responsive
layout require deliberate design; selecting React does not supply them.

At the [inspected repository revision](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
the web interface is unimplemented. Component customization, response rendering,
and conversation persistence remain implementation work. This record adds
no frontend packages, pages, or runtime behavior.

## Follow-up and revisit conditions

Reference the decision in the design index when integrating it. Establish
the frontend package manifest, lockfile, supported Node.js version, and
type-check/build commands. Update the setup instructions to explain this
frontend tooling alongside the existing Python workflow, following ADR 008.
Configure shadcn/ui's aliases and Tailwind integration within the web app;
review generated component code and include only the selected controls.

Verify the chat against the backend contract, including pending states and
errors, and verify the built page and assets through FastAPI.
Detailed conversation and error contracts remain under
[#42](https://github.com/farisabujolban/lootern/issues/42).

Revisit if the deadline or available frontend skills make the toolchain
impractical, or if public pages, server rendering, or richer routing become
requirements. Preserve this record's rationale in a linked successor ADR
when the frontend architecture changes.
