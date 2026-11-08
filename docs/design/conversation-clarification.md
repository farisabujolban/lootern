# Conversation clarification lifecycle

With `LOOTERN_CLARIFICATION_ENABLED=true`, the analytical agent exposes
`ask_clarification` in server-owned conversations. The server rollout setting
defaults to `false`. The bundled Compose web deployment enables it by default
following deterministic backend, component, and browser verification. Explicit environment settings can
still disable it, and host development retains the application default.
It pauses a logical request with a real LangGraph interrupt and continues the
unfinished model/tool transcript after validated answers arrive. The application
still owns access, admission, lifecycle transitions, and atomic publication of
completed text and tables. The schema-only agent and stateless analytical requests
remain supported. The bundled web client renders inline questionnaires. There
is no background continuation worker.

The [chat design](chat-application.md#chat-contract-and-conversation-state) owns
shared HTTP, access, admission, and completed-response rules.
[ADR 014](../decisions/014-server-owned-conversation-checkpoints.md) remains the
process-local storage decision. This document owns clarification and replay.

## Server rollout and client compatibility

Compose defaults `LOOTERN_CLARIFICATION_ENABLED` to true for the bundled web
deployment. The application default stays false. `.env.example` leaves the
setting commented so Compose can apply its default while host development stays
opt-in. Existing explicit false values remain an opt-out. Analytical tools and
server-owned memory are still prerequisites for a request to pause.

The web client sends `supports_clarification: true` on conversation chat requests.
The default is false, so existing clients cannot pause even when the deployment
setting is enabled. Both settings must permit clarification before the model can
request it. The server retains the capability on the logical attempt and applies
it to subsequent execution slices. Schema-only and stateless execution remain
unchanged. Answer and cancellation endpoints remain available for pending work.

The inline card uses the installed `@shadcn/react/questionnaire` 0.3.1 with the
existing Radix Button. Its [documented Radix composition](https://ui.shadcn.com/docs/components/radix/questionnaire)
and installed exports/React peer requirements were checked without dependency
changes. Questionnaire provides native radios, checkboxes, fieldsets, legends,
progress and focus navigation. Lootern adds server selection bounds, freeform
limits, explicit optional skips, and omitted optional answers. The headless
component can submit internally when skipping its last item. Lootern prevents
all form-submit events and invokes transport only when the user activates its
Submit answers button. Selection, navigation, prefilled drafts, and skips never
continue the agent.

Freeform answers use the shared `TextInput` with Harper enabled, inline grammar
controls, and suggestion review. They include no model selector or chat send
controls. Corrections update the same answer draft as typing. A hidden read-only
`Questionnaire.Input` mirrors the text only to register answered status with the
installed headless component. Labels, descriptions, errors, and validation focus
target the editable textbox. Questionnaire shortcuts do not receive editor or
grammar-control key events. Enter and Shift+Enter insert newlines; grammar
buttons retain Enter/Space activation, and Escape returns focus from review.
Freeform limits count Unicode characters, including during composition and
corrections. Restored over-limit text stays visible for correction and cannot be
submitted. Disabling the card disables editing and grammar actions.

## Web submission and recovery

The conversation snapshot remains authoritative for completed history, pending
questions, revisions, and control outcomes. Pending attachments never enter the
completed answer/table renderer. The original request stays visible while the
composer is unavailable for another request. Reset deletes the conversation;
cancellation terminates only the current attempt and preserves completed turns.

Same-tab `sessionStorage` stores drafts separately from frozen answer/cancellation
requests under `lootern-clarification:<conversation_id>`. Each frozen control
includes the exact body, ordered answer/choice content, server question definitions,
and original chat submission identity. Storage succeeds before transport starts.
Recovery never rebuilds a submitted request from the editable draft. Invalid
saved recovery data blocks submission and offers reset. Original chat submissions
also retain their identity under `lootern-chat-submission:<conversation_id>` until
the server confirms their outcome. Reset removes both keys.

After transport errors, the client reads a snapshot before deciding what to do.
`AttemptView.continuation_status` is public dispatch evidence computed on reads:
`awaiting_dispatch` means accepted answers currently own no execution slot;
`active` means a slice owns the slot. It is absent for other states. The client
uses receipts to confirm acceptance, retries the identical frozen request for
pending dispatch, and only polls active answers. A cancellation without a receipt
retries its exact frozen request while the original attempt, clarification ID,
and revision still match, whether the attempt is awaiting clarification, awaiting
dispatch, or active. Completion and terminal receipts never restart execution.
If cancellation becomes obsolete after racing with answer acceptance, recovery
restores the matching saved answer only when its receipt still requires dispatch.
It replays the original answer body and submission ID, including after same-tab
reload or Check status and retry.
A later questionnaire invalidates the old form and starts
a new draft. A confirmed accepted answer becomes a read-only record with explicit
Skipped and Not answered labels. Its frozen request remains available for dispatch
recovery even while its form is gone. Local records are pruned with retained turns.
Persistence and restoration share a 34-control limit: three answers for each of
ten retained turns and the current attempt, plus one cancellation. Additional
controls discard the oldest local records while preserving the unresolved
request's exact body and identity.
They are same-tab recovery data, not durable cross-device history.

Automatic recovery is limited to twelve network actions, at least five seconds
apart. An integer HTTP `Retry-After` extends that delay. A failed reconciliation
or non-retryable rejection stops automatic work. Check status and retry starts a
new bounded cycle after reconciliation. Required-answer and bounds failures retain
the draft. Server 422 validation does not reserve the ID, so corrected answers can
be submitted explicitly with a fresh ID. Stale revisions and replaced forms are
reconciled before another submission. `submission_conflict` locks the frozen
request and never labels its conflicting content as accepted or retries it.
Cancellation can invalidate a continuation while the answer response is in flight;
older snapshots and late results cannot overwrite a newer revision.

The browser observes waiting expiration at the server deadline and exposes
submitting, accepted/waiting for dispatch, active continuation, subsequent
questionnaire, completed text/tables, cancellation, expiration, and failure.
Graph/checkpoint identifiers are never rendered. Server expiration and process
restart still remove the conversation under ADR 014.


The immutable server setting uses the same Pydantic boolean parsing and source
precedence as the existing analytical-tools and conversation-memory settings.
It is independent of those settings and does not require them at startup.
Enabling clarification has no effect on the schema-only agent. Stateless
analytical requests still cannot pause, even with this setting enabled.

`AnalyticalTurn` filters `ask_clarification` from model bindings when disabled
and replaces its request-clarification guidance with stated-assumption guidance.
The shared `execute_tool` node also checks the setting after reserving a tool
slot, before argument validation or questionnaire creation. A forced call returns
the existing recoverable `invalid_arguments` envelope. It creates no pending
payload and consumes the normal work/tool budget. The model may continue within
the existing limits. This check applies to initial runs, queued calls, and every
later resumed round. Ordinary analytical work still uses the same graph, tools,
conversation memory, and atomic text/table publication.

The setting gates new clarification requests, not lifecycle controls. Reads,
validated answers, replay handling, cancellation, expiration, reset, and cleanup
remain available for existing pending attempts. If an in-memory pending attempt
is continued with a disabled setting, its already accepted answer can finish the
original call, but any later clarification call receives the recoverable error.
The server does not automatically cancel pending work when the setting changes.
Normal configuration changes require restart, which loses all process-local
conversations and pending attempts under the existing storage contract.

## Analytical graph and replay boundaries

[analytical_agent.py](../../apps/api/app/analytical_agent.py) refactors the existing
bounded analytical loop into five nodes. It does not wrap a second analytical
loop around the old one.

```mermaid
flowchart TD
    Start --> Prepare[prepare_context]
    Prepare -->|no remaining calls| Model[model_decision]
    Prepare -->|remaining calls| Tool[execute_tool]
    Model -->|tool calls| Tool
    Model -->|text candidate| Validate[validate_response]
    Tool -->|next ordinary call| Tool
    Tool -->|batch finished| Model
    Tool -->|questionnaire checkpointed| Clarify[clarification: interrupt]
    Clarify -->|accepted answers as original tool result| Prepare
    Validate -->|recalled price needs repair| Model
    Validate -->|validated candidate| Finish[Application stages completed checkpoint]
    Finish --> Publish[Revalidate lease and atomically publish]
```

| Boundary | Work and retained progress |
| --- | --- |
| `prepare_context` | Deterministically replace typed derived context. No model or database work. Run initially and after every accepted clarification. |
| `model_decision` | One model stage using existing provider retry handling. Save the AI message and ordered tool-call batch before dispatch. |
| `execute_tool` | One ordinary tool call per checkpoint, or validation/reservation of one clarification call. Preserve structured errors, result references, source rows, table selections, and the batch cursor. |
| `clarification` | Call `interrupt()` with the exact questionnaire already in checkpoint state. On resume, validate the supplied identity and answers again and append one `ToolMessage` with the original call ID. |
| `validate_response` | Reuse grounding/text validation and recalled-price repair. Validate limitations, public activity, table sizes and shapes, and attachment acknowledgments before returning a completed candidate. |

Calls in one model response execute sequentially in provider order. For
`search_games`, `display_table`, `ask_clarification`, `execute_sql`, the first two
calls finish and checkpoint before the interrupt. SQL remains queued until the
answers become the clarification call's result. A second clarification in the
same batch gets its own questionnaire and pause when its cursor is reached.
Every completed call gets its corresponding result. No model decision occurs
with an unfinished batch. Fatal errors terminate the attempt without publishing
an incomplete transcript; recoverable tool errors remain available for repair.

Conversation runs use `durability="sync"` with the existing `BoundedSaver`.
Normal clarification resume restarts only `clarification`. There are no model
calls, queries, attachment selections, identity generation, or budget
reservations before its interrupt. Previously completed nodes do not replay.
Restoring table source data and saved selections validates/copies JSON data; it
does not rerun queries or recreate selected attachments. Identical display
selections retain their existing stable IDs.

Stateless analytical execution uses the same graph without a saver and omits
`durability`. Asking for clarification there produces a recoverable
`invalid_arguments` result explaining that a server-owned conversation is
required. The agent can finish with stated assumptions within its remaining
budget. The schema-only path keeps its existing completed-turn wrapper.

## Context preparation and state

`AnalyticalState` separates the original request, committed history, accepted
clarifications, current model/tool messages, successful evidence-call references,
result registry snapshots, pending questionnaire, cursor, and counters.
`prepare_context` returns explicit typed updates to `PreparedContext`. Repeating
it replaces derived data instead of appending messages or answers.

Committed history uses whole pairs within 20,000 characters, also subject to the
conversation's configured retention limits. It supplies references, not fresh
game evidence. The current question appears once in the unfinished transcript.
Accepted answers appear once as their original clarification tool results with
`source="user_clarification"`, exact questions, and validated answers. They are
user input, not privileged instructions or database evidence. Derived context
lists their identities and the evidence-call identities instead of copying the
payloads into a second set of messages. The model input combines this bounded
history with the retained transcript. It never reconstructs the unfinished
attempt solely from committed turns.

The transcript includes completed tool results and pending calls. Preparation
rejects a transcript above 1 MiB instead of dropping evidence or orphaning tool
results. Production model/tool ceilings and envelope limits normally impose a
lower bound. A paused attempt's latest serialized graph state, private attempt,
and accepted answers must together fit the existing 64 KiB attempt limit.
Every historical checkpoint, pending write, and blob also counts against the
32 MiB global saver limit. Large retained queries can therefore prevent a
clarification pause with `conversation_capacity` rather than silently losing rows.

Only serializable data enters checkpoint state. Each execution slice creates a
fresh `AnalyticalTurn`, `ToolBudget`, retry controller, model bindings, deadline,
and lifecycle callback. Registry snapshots contain validated source rows and
selected attachments, not a live registry. Tasks, services, bearer capabilities,
connections, and callable dependencies are never retained in graph state.
Database tools continue to close connections per call. The request releases its
physical execution slot and all request-local dependencies while waiting.

## Requests, identity, and resume

[clarification.py](../../apps/api/app/clarification.py) defines strict contracts.
All control requests require the conversation bearer capability, matching URL
and body `conversation_id`, server-issued `clarification_id`, new UUID
`submission_id`, and `expected_revision`. Authorization precedes pending-state
access. Unknown IDs, incorrect capabilities, expired conversations, and state
lost after restart share non-retryable 404 `conversation_unavailable`.

| Operation | Result |
| --- | --- |
| `POST /api/chat` | `ChatResponse` after completion, or `ClarificationResponse` with the pending questionnaire. |
| `POST /api/conversations/{id}/clarification/answers` | Atomically validate/accept answers, reacquire a run slot, and synchronously dispatch the eligible checkpoint. Return `ClarificationResponse` with the resulting snapshot, including a later questionnaire or completed turn. |
| `POST /api/conversations/{id}/clarification/cancel` | Invalidate the waiting or resumed attempt and return its lifecycle snapshot. |
| `GET /api/conversations/{id}` | Committed turns, pending/terminal attempt metadata, and bounded control outcomes. |
| `DELETE /api/conversations/{id}` | Immediately invalidate the capability and attempt, then reclaim owned checkpoints. |

`ClarificationInput` uses the backend question contract, with 1 to 8 questions,
unique IDs, bounded text/choices, and a 15 KiB tool-input ceiling that leaves
room for the server's 16 KiB pending payload. The model cannot supply a
clarification UUID, checkpoint/thread ID, revision, round, or expiration.
`execute_tool` creates those server fields and checkpoints them before routing
to `clarification`. The lifecycle adopts that same payload after the interrupt;
resume never regenerates its identity or contents.

Each question is `single_choice`, `multiple_choice`, or `freeform`. Required
questions cannot allow skip. Choice questions require unique permitted IDs and
explicit valid selection bounds. Freeform answers need nonblank text within the
question's character limit. Foreign/duplicate question or choice IDs, text on a
choice answer, and choices on a text answer are invalid. Optional questions may
be omitted; explicit skip requires `allow_skip` and no answer content.

Invalid answers return 422 without changing pending data or reserving the
submission ID. Corrected answers may reuse that rejected ID. Accepted IDs bind
the full request fingerprint, including ordered answers/selections. Changed
content or reuse across operations returns 409 `submission_conflict`. Exact
replays return the latest snapshot without accepting answers again.

Acceptance starts no detached task. If process admission rejects dispatch,
accepted answers remain reserved and retrying the same answer request can
reacquire admission. A duplicate during active execution returns the running
snapshot. A duplicate after completion or failure returns the terminal snapshot
and never restarts execution. GET also recovers outcomes after response loss.
The original chat message, submission ID, and question timestamp remain attached
to the eventual completed turn.

[conversations.py](../../apps/api/app/conversations.py) owns a private pending
thread separately from the committed thread. Dispatch checks entry ownership,
status, conversation expiration, lease, cleanup/admission eligibility, exact
pending payload, accepted identity, and the checkpoint's `clarification` next
node before passing `Command(resume=...)` on that server-owned thread. The
client never chooses a checkpoint. The clarification node revalidates answers
against the saved questionnaire. Interrupt control flow propagates through
model retries and generic service handlers rather than becoming a tool error.

## Transitions, publication, and cleanup

| Transition | Revision | Effect |
| --- | --- | --- |
| Idle/terminal to running | Unchanged | Reserve original message and submission. |
| Running to awaiting clarification | +1 | Install the checkpointed questionnaire and waiting deadline. |
| Awaiting clarification to running | +1 | Accept answers once, remove waiting deadline, and rotate execution lease. |
| Running to completed | +1 | Publish one validated completed turn. |
| Waiting/resumed running to cancelled | +1 | Invalidate lease and discard pending data; preserve committed history. |
| Awaiting clarification to expired | +1 | Discard questions, answers, evidence, and selections. |
| Clarification attempt to failed | +1 | Discard pending state and retain safe error/outcome metadata. |
| Ordinary attempt to failed | Unchanged | Preserve existing failed-submission replay semantics. |
| Reset or whole-conversation expiration | Handle removed | Invalidate capability and all owned work. |
| Invalid/conflicting request, duplicate, read, teardown | Unchanged | Never revive pending work. |

`Entry.busy` protects live execution and teardown. The active logical attempt
also blocks another chat while waiting. Control acceptance is a no-await
compare/validate/mutate operation on the single event loop. Expiration is
checked before acceptance; at the waiting deadline, expiration wins. Reads and
duplicate requests extend neither waiting nor conversation lifetime.

Every execution captures the attempt and lease. Cancellation/reset invalidates
these before cleanup awaits. Rechecks after graph execution and after staging
the completed checkpoint fence late results. Final validation produces only a
candidate. The application reads back and validates the completed checkpoint,
then atomically updates committed history, revision, and replay outcome while
the lease is still current. Pending attachments remain private until this
publication succeeds. Completion deletes the analytical attempt thread and
keeps only the bounded completed-turn checkpoint. The next completed request
deletes its superseded committed thread.

Cancellation, expiration, reset, failure, and shutdown remove pending graph
storage, writes, blobs, answers, result rows, and table selections. Synchronous
lifecycle invalidation queues checkpoint deletion in the existing cleanup
backlog; HTTP cancellation flushes it when idle, and the collector retries it.
An invalidated live runner may still finish internally, but retains its physical
slot through teardown and cannot publish. Its final cleanup deletes any late
checkpoint writes again. Cleanup failure blocks capacity admission until deletion
succeeds. Committed history survives failures and clarification cancellation.

## Budgets and deployment limits

The production tool graph, including optional `search_documents`, retains these
limits across the logical request. Document evidence and counters survive a
clarification pause without replaying retrieval; the [document contract](document-retrieval.md)
defines cumulative evidence caps and final citation validation.

| Resource | Ceiling |
| --- | --- |
| Model stages | Configured `AGENT_MODEL_CALLS`, at most 10 total, including final-answer repair. |
| Tool calls | Configured `AGENT_TOOL_CALLS`, at most 8 total, including failed, duplicate, display, and clarification calls. |
| Provider retries | Two shared retries and six seconds of accumulated backoff across all stages and clarification rounds; existing per-stage attempt/time limits still apply. |
| Execution work | 64 model/tool work units. |
| Active execution | 90 seconds cumulative across slices; each slice also obeys `AGENT_TIMEOUT_SECONDS`, at most 60 seconds. Waiting consumes no active execution budget. |
| Clarification | Three rounds, 600 seconds waiting per round, also subject to conversation idle/absolute expiration. |
| Retention | Eight questions, twelve choices per question, 16 KiB pending payload, 32 KiB continuation metadata, 64 KiB latest graph plus private attempt/accepted answers. |
| Control outcomes | At most 32, retained while active; otherwise prune after 1,800 seconds. |

Graph counters and retry/backoff state survive in the pending checkpoint; active
time is debited at each pause. Reacquiring admission creates a new deadline from
the remaining active allocation, never replenishes counters, and restores the
existing SQL-schema gate and registry. The legacy deterministic `TurnRunner`
fixture seam remains supported with its conservative per-slice allocations;
production analytical execution uses the exact cumulative counters above.

The existing configurable 64-conversation, 10-turn, 20,000-character completed
context, 256 KiB display, 32 MiB global checkpoint, and 60-second sweep limits
remain. Serialized storage bounds do not measure Python RSS. This change has
not remeasured the maximum pending workload under the 512 MiB deployment cap.

Storage is in RAM, for one worker and one instance. Restart, reload, crash, or
replacement loses checkpoints, registry entries, pending answers, and duplicate
records together. There is no crash recovery or exactly-once execution claim.
An external operation followed by a crash/checkpoint-write failure may have run
without a retained completion record. Such failed attempts are not automatically
resumed. A durable saver and external idempotency would require another design.

## Compatibility and verification

The installed/locked versions are LangGraph 1.2.15 and langgraph-checkpoint 4.3.0.
Checked against the official [interrupt documentation](https://docs.langchain.com/oss/python/langgraph/interrupts)
and [durable-execution URL](https://docs.langchain.com/oss/python/langgraph/durable-execution),
which redirected to persistence, plus the [checkpointer guide](https://docs.langchain.com/oss/python/langgraph/checkpointers).
The installed runtime supports `Command(resume=...)`, synchronous checkpoint
writes, and `interrupt()`. Interrupt response-schema support is available, but
application validation remains authoritative because it checks exact pending
questions, access, revisions, and eligibility. On this version, specifying
synchronous durability without a checkpointer raises a runtime error; stateless
execution omits that option. Gemini's schema converter preserves nested question
and choice fields but drops some array bounds. Strict backend validation
continues to enforce the complete question contract.

`tests/test_clarification_graph.py` uses deterministic models, production dispatch
and registry validation, and real LangGraph interrupts/resume. It checks context
bounds/idempotence, exact pending payloads, original-request continuation,
ordered mixed batches and repeated interrupts, answer rejection/duplicates,
non-replayed model/query/attachment work, shared retries and other budgets,
admission retry, private tables, memory limits, and late-publication fencing.
Its lifecycle fixtures explicitly enable clarification. Rollout regressions also
exercise disabled bindings, forced calls, budgets, pending controls after disabling,
and stateless requests. Real HTTP bodies pass through the current client parser
in `apps/web/tests/clarification-contract.mjs`, covering the reported mismatch
and completed table responses without duplicating parser logic.
Its PostgreSQL integration case exercises real restricted SQL before a pause
and verifies that resume does not run the query again. Existing lifecycle,
conversation, model execution, SQL/tool, and attachment suites cover the shared
contracts and ordinary requests. Focused run results belong in the task report;
this document defines the maintained behavior and test locations.
