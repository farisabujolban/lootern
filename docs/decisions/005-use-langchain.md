# ADR 005: Use LangChain for agent orchestration and LLM integration

**Related issue:** [#41](https://github.com/farisabujolban/lootern/issues/41)

**Related decision:** [ADR 004: PostgreSQL access with Psycopg 3 and explicit SQL](004-use-psycopg3.md)

## Context and decision drivers

Lootern's [submitted proposal](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#application-and-users)
describes one large language model, or LLM, agent answering natural-language
questions about Steam games. Questions can require several database tool
calls and an answer combining their results. The application needs both a
model integration and orchestration of that repeated model-and-tool exchange.

The [implementation plan](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#implementation-plan)
records conflicting references to LangChain and a custom function-calling
loop using Gemini. A single implementation approach must resolve that
ambiguity while preserving the proposed tools and database behavior.

The decision favors a framework that supports Gemini and custom Python tools,
manages repeated tool calls, reduces the work needed to switch model providers,
and leaves SQL and database policies under the application's control.

## Decision and rationale

Use **LangChain for agent orchestration and LLM integration**, with its
[Gemini model integration](https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai)
for the proposal's intended provider. Use the
[LangChain agent API](https://docs.langchain.com/oss/python/langchain/agents)
with application-owned Python tools instead of writing a separate
provider-specific orchestration loop.

Use LangChain's [standard model interface](https://docs.langchain.com/oss/python/langchain/overview#standard-model-interface)
to keep orchestration and tool definitions independent of direct
provider-specific SDK calls. Gemini is the initial integration. Switching to
another supported provider should primarily change the model adapter and
configuration while retaining the database tools and agent flow. This reduces
provider coupling; it does not guarantee identical capabilities or results
across models.

The model requests a tool and supplies its arguments. LangChain dispatches
the request to the registered tool and returns its result to the model.
The exchange continues until the agent produces an answer or the
application's execution limits stop the run. Model-native function calling
remains the mechanism for requesting tools; LangChain manages the surrounding
execution flow.

Register the proposal's `get_database_schema()`, `search_games(keywords,
filters)`, and `execute_sql(query)` as custom tools. Their implementations
use Psycopg 3 and explicit SQL as defined in ADR 004. LangChain does not
replace the database driver, relational schema, or project-specific queries.

This resolves the orchestration conflict by choosing LangChain to implement
the proposed agent behavior. Preserve the submitted proposal as the scope
record and document this implementation choice separately. The exact Gemini
model, package versions, and provider configuration remain implementation
choices to verify against availability and project constraints.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| [Custom Gemini SDK function-calling loop](https://ai.google.dev/gemini-api/docs/function-calling) | A small agent where direct control and fewer orchestration dependencies take priority | Requires project-owned message and tool-loop handling, plus an adapter design for switching providers. LangChain supplies these abstractions at the cost of additional dependencies. |
| [Direct LangGraph orchestration](https://docs.langchain.com/oss/python/langgraph/overview) | Explicit branching workflows or custom state transitions beyond the ordinary agent loop | The proposal calls for one agent using predefined tools. LangChain supplies that loop without designing a custom graph. |

[LangChain agents use LangGraph internally](https://docs.langchain.com/oss/python/langchain/overview).
Choosing LangChain's agent API therefore differs from building the workflow
directly with LangGraph; it does not exclude LangGraph as a dependency.

## Consequences and boundaries

The application gains a documented model-and-tool interface and a framework
implementation of the agent loop. The accepted tradeoff is additional
dependencies and framework behavior that developers must understand, test,
and maintain when upgrading packages. Provider changes still require the
appropriate integration package, credentials, and configuration, and checks
of tool-calling support, answer quality, latency, cost, and rate limits.
Provider-specific options may require additional adaptation.

The application remains responsible for tool input validation, parameterized
search queries, read-only analytical SQL validation, and restricted database
permissions. Framework use does not establish that an answer is correct.
Answers must follow retrieved results and explain empty results or missing
data without inventing values.

Define tool contracts, timeouts, tool-call limits, retry behavior, and error
handling under [#42](https://github.com/farisabujolban/lootern/issues/42).
Define database permissions under [#43](https://github.com/farisabujolban/lootern/issues/43).
The application must also define conversation isolation and history handling;
this ADR does not select a persistence mechanism or automatic defaults.

At the [inspected repository revision](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
the agent and database tools are unimplemented. This record defines the
framework choice, not a completed or tested agent. The web interface and
remaining runtime dependencies are separate parts of #41.

## Follow-up and revisit conditions

Reference this decision in the design index when integrating it. During
implementation, add LangChain and its Gemini integration through uv, commit
dependency metadata and the lockfile together, and test tool execution and
answers against known SQL results. Cover a question requiring multiple tool
calls as well as empty results, tool failures, and execution-limit handling.

Revisit if the framework obstructs required tool policies, provider support
becomes unsuitable, or the application needs explicit workflows beyond the
agent API. A later change to custom orchestration or direct LangGraph should
use a linked successor ADR that preserves this record's rationale.

Conversation-state follow-up: [ADR 014](014-server-owned-conversation-checkpoints.md)
selects server-owned in-memory checkpoints and links the proposed chat behavior.
It preserves this framework decision and does not imply that conversation
memory has been implemented.
