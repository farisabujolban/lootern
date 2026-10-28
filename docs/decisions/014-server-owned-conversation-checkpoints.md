# ADR 014: Keep conversation state on the server using in-memory checkpoints

Related decisions: [005, LangChain orchestration](005-use-langchain.md),
[006, FastAPI](006-use-fastapi.md), and
[010, one application image](010-containerize-built-application.md).
Implementation design: [Chat conversation state](../design/chat-application.md#chat-contract-and-conversation-state).

## Context and decision drivers

At revision `fcab97c`, the browser displays completed questions and answers but
sends empty history. FastAPI creates one `ChatService` during application
lifespan, while each submission starts fresh agent messages. The schema path
uses LangChain `create_agent`; the opt-in analytical path uses a bounded manual
loop over LangChain model/tool interfaces. Neither path has conversation memory.
The chat design previously proposed sending browser-owned user/assistant pairs
to a fresh backend agent on every request.

Follow-up questions need earlier conversational context. The chosen direction
makes the server authoritative over that context, without accepting client
claims about previous assistant or tool messages. Memory is limited to one
chat. Persistence across server restarts, cross-chat preferences, and durable
chat archives are outside the initial requirement.

The inspected Dockerfile runs Uvicorn with one worker, and Compose defines one
application service. The current admission limiter is already process-local.
This deployment can keep live conversation state in one process. PostgreSQL
stores catalog data through a restricted reader; its availability does not
create a requirement for writable conversation tables.

## Decision and rationale

Use server-owned conversation state with an application-scoped LangGraph
`InMemorySaver`, the checkpoint mechanism underlying LangChain agents. This
records the selected architecture; the linked design describes the default-off
implementation and its deployment boundaries. Use a shared checkpointed conversation wrapper around both
existing agent paths, with completed-turn publication controlled by FastAPI.
Keep LangChain responsible for model/tool integration and the schema agent loop
under ADR 005. The wrapper does not replace the analytical tool policy or its
execution limits.

Each public conversation maps to private checkpoint threads. Publish a new
completed checkpoint only after response validation. Failed or interrupted
attempts remain private and are deleted, so later turns never inherit partial
work. Keep access capabilities, revision checks, duplicate protection,
expiration, memory bounds, and cleanup in the application. A checkpointer
provides storage, not these service guarantees.

The browser sends a conversation ID, access capability, stable submission ID,
expected revision, and current question. It renders the bounded server snapshot
and retains an unsent draft. It no longer chooses or supplies conversational
history. This replaces the browser-history proposal in the chat design; it
does not replace ADR 005's framework decision. A temporary stateless
compatibility path continues accepting only omitted or empty history.

An in-memory saver meets the stated lifetime requirement without a database
migration or additional write credentials. Accept loss on restart, reload,
container replacement, and crash. Require one worker and one application
instance while this policy is enabled. Document this limit explicitly rather
than presenting ephemeral memory as durable production storage.

## Alternatives and rationale

| Alternative | Fit and tradeoff |
| --- | --- |
| Browser-managed history from the previous design | Avoids server retention and cleanup, but lets the client rewrite context and requires clients to send growing history. It does not meet the selected server-ownership direction. |
| Application dictionary of message lists | Could provide server ownership, but requires a separate conversation-state format and save/load path. Checkpoints provide a framework-compatible state boundary for both agents; application lifecycle and access policies are still necessary. |
| SQLite/file checkpoint storage | Useful if one host must survive process restart. Introduces filesystem write permissions, volume/locking, retention, and backup obligations without a current durability requirement; does not provide general multi-replica storage. |
| Shared PostgreSQL checkpoint storage | Useful when any worker must serve a conversation or memory must survive process replacement. Adds checkpoint write credentials, schema setup/upgrades, operational retention, and storage availability to the chat path. Existing catalog PostgreSQL is not sufficient justification by itself. |
| Checkpointer only on schema `create_agent` | Simple for that path, but does not integrate the analytical manual loop. Replacing that loop immediately with a generic agent would require re-establishing its explicit tool policies. The shared wrapper retains those policies. |

## Consequences and boundaries

The server controls conversation isolation and which completed context reaches
the model. Both agent modes can answer follow-ups through the same contract.
The browser cannot inject remembered assistant/tool messages. Server ownership
does not make stored text trusted instructions or database evidence. Every
submission starts fresh budgets and must retrieve current facts through tools.

The application now retains prompts and answers temporarily in RAM. It must
protect conversation access, bound retained state and checkpoint versions,
expire idle conversations, delete reset/failed threads, and avoid logging
contents or secrets. Serialized-size accounting needs measured resident-memory
headroom. More than one worker can route a request to a process with no matching
state; sticky routing does not solve worker loss. Restart intentionally makes
old handles unavailable, including duplicate-submission records.

Checkpoint steps are not an HTTP transaction. The application must distinguish
uncommitted input/partial checkpoints from completed turns, serialize same-chat
requests, and reconcile response loss without duplicate execution. Rotating
private attempt threads and publishing a committed pointer adds application
logic, in exchange for avoiding partial-history recovery and mid-run replay in
the initial scope. There is no promise of exactly-once provider billing after a
crash.

If later requirements select durable storage, checkpoint access must use a
separate narrowly writable role and explicit schema maintenance. Do not grant
checkpoint writes to `lootern_reader`, weaken its read-only catalog checks, or
supply catalog owner credentials to the application.

## Follow-up and revisit conditions

The existing chat design owns endpoint contracts, lifetimes, failure semantics,
retention defaults, tests, rollout, and rollback. Task plans belong in issues or
PRs under the root documentation conventions. This ADR does not install a
saver, change application code, or establish completed implementation.

Revisit before multiple workers/replicas, routing-independent continuity,
restart survival, durable archives, cross-device access, public accounts, or
mid-run recovery become requirements. Also revisit if measured memory usage,
cleanup cost, or checkpoint compatibility cannot meet the bounded local
workload. A shared/durable saver should follow the demonstrated requirement,
not the presence of a PostgreSQL service.

## Sources

Repository evidence and installed-package compatibility are recorded in the
[chat design](../design/chat-application.md#checkpoint-compatibility-and-repository-evidence).
LangChain documents [thread-level memory](https://docs.langchain.com/oss/python/langchain/short-term-memory),
and LangGraph documents [checkpoints and pending writes](https://docs.langchain.com/oss/python/langgraph/checkpointers)
and [RAM loss on restart](https://docs.langchain.com/oss/python/langgraph/persistence).
