# Conversation clarification lifecycle

The existing process-local `Conversations` registry now reserves an unfinished
attempt while it waits for clarification. Completed history still comes only
from the wrapper's validated, privately staged turn publication. The schema and
analytical agents cannot request clarification yet. There is no clarification
tool, real LangGraph interrupt, context-preparation node, questionnaire, durable
storage, or background continuation worker in this change.

The [chat design](chat-application.md#chat-contract-and-conversation-state) owns
the shared access, admission, checkpoint, and completed-response rules.
[ADR 014](../decisions/014-server-owned-conversation-checkpoints.md) remains the
storage decision. This document owns the added backend lifecycle contract.

## Requests and recoverable responses

[clarification.py](../../apps/api/app/clarification.py) defines strict Pydantic
contracts. All control requests require the conversation's bearer capability,
`conversation_id`, server-issued `clarification_id`, a new UUID `submission_id`,
and nonnegative `expected_revision`. The URL and body conversation must agree.
Authorization runs before pending-state access. Unknown conversations, incorrect
capabilities, expired conversations, and lost state after restart share the
existing non-retryable 404 `conversation_unavailable` response.

| Operation                                            | Result                                                                                                                                                         |
| ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /api/conversations/{id}/clarification/answers` | Validate every answer against the exact pending payload, atomically accept, and return `ClarificationResponse`.                                                |
| `POST /api/conversations/{id}/clarification/cancel`  | Atomically invalidate a waiting or resumed attempt identified by its latest clarification and return `ClarificationResponse`.                                  |
| `GET /api/conversations/{id}`                        | Existing completed turns plus `attempt` and bounded control-request `outcomes`.                                                                                |
| `DELETE /api/conversations/{id}`                     | Invalidate the capability and attempt immediately, then reclaim committed checkpoints. Allowed during execution, including resumed execution.                  |
| `POST /api/chat`                                     | Existing `ChatResponse` for completion; `ClarificationResponse` if the internal seam suspends. Ordinary production agents still return only completed answers. |

`ClarificationResponse` contains the responding HTTP request ID, conversation
and operation submission IDs, current revision, and a full snapshot. Its
`snapshot` property distinguishes it from a completed response with `answer`.
Pending snapshots expose the original message, logical attempt ID, original
submission/request IDs, status, questions, round, and expiration. They exclude
accepted answer contents, retained evidence, private checkpoint references,
execution resources, and pending attachments. Terminal attempt metadata includes
an error code where applicable. Completed turns retain the original chat
submission ID, message, and question timestamp. The final response request ID
identifies the execution that produced the answer.

An answer response means acceptance, not execution completion. Acceptance starts
no task and acquires no global execution slot. A future graph dispatcher must
call the internal continuation seam using fresh request execution resources.
This is safe to expose now because production agents have no suspension path.
There is no production mechanism for generating pending questions in this step.

Every response retains the existing error envelope and `Cache-Control: no-store`.
`revision_conflict` includes `current_revision`. `clarification_conflict`,
`clarification_pending`, and `conversation_busy` tell the caller to refresh,
answer, cancel, or wait for active-request teardown. No request waits for a
conflicting conversation submission. Capacity rejection leaves the logical
attempt recoverable through GET, retry, or reset.

## Questions, answers, and identity

Each pending payload has a fresh server UUID. Question and choice IDs remain
stable within that payload. IDs may repeat in a later round, but the new
clarification UUID and revision prevent old questions from becoming valid again.
IDs never authorize access.

Questions specify `single_choice`, `multiple_choice`, or `freeform`, a required
flag, and an explicit `allow_skip` flag. Required questions cannot permit skip.
Single choice requires exactly one permitted choice ID. Multiple choice has
explicit minimum and maximum selection counts. Duplicate or foreign choice IDs,
foreign or repeated question IDs, text attached to choices, and choices attached
to text are invalid. Freeform answers must be nonblank and respect the exact
question's `max_freeform_chars`. Limits count Python Unicode code points, while
payload retention separately limits UTF-8 bytes.

Optional questions may be omitted. An explicit `{question_id, skipped: true}`
is valid only when `allow_skip` is true and contains neither text nor choices.
Empty answers are not an implicit skip. Omission and explicit skip remain
distinguishable in the accepted answer contract.

Invalid answers return 422 `invalid_clarification_answers`. They change no
revision, question, accepted answer, or duplicate record. A corrected request
may reuse its rejected submission ID. Once accepted, that ID identifies the
entire request, including operation, conversation, clarification, expected
revision, ordered answers, and ordered selections. Object keys are canonicalized
before hashing; list order remains significant. Reuse with different content,
or reuse across chat/answer/cancellation operations, returns 409
`submission_conflict` while its identity record is retained.

A matching accepted control request returns a fresh response with the current
snapshot, without accepting again or invoking a runner. `outcomes` associates
the submitted ID with its attempt, original chat submission ID, operation, acceptance revision, and latest
status. A caller that loses either an acceptance or completion response can GET
or replay the same request. Completed content is available in retained turns;
normal whole-turn trimming can eventually remove that content. A duplicate
original chat request while its attempt waits or has accepted answers also
returns the current lifecycle snapshot. Existing latest-completed and failed
chat replay contracts remain in place.

## Transitions and revisions

`Entry.busy` continues to protect a live request through execution and teardown.
`Entry.attempt` is the logical reservation. Its active statuses prevent another
chat submission even when `busy` is false. There is one publication path and
one active attempt per conversation.

| Transition                                                       | Revision change | Effect                                                                                             |
| ---------------------------------------------------------------- | --------------- | -------------------------------------------------------------------------------------------------- |
| Idle or terminal to running                                      | None            | Reserve the original message and submission; do not alter completed history.                       |
| Running to awaiting clarification                                | +1              | Install a new clarification UUID, bounded continuation, and waiting deadline.                      |
| Awaiting clarification to running                                | +1              | Accept answers once, rotate the execution lease, retain the original logical request.              |
| Running to completed                                             | +1              | Use the existing validated checkpoint publication boundary; append one completed pair.             |
| Waiting or resumed running to cancelled                          | +1              | Invalidate the lease and discard pending data; preserve committed history.                         |
| Awaiting clarification to expired                                | +1              | Expire at the waiting deadline and discard pending data; preserve committed history for retrieval. |
| Clarification attempt to failed                                  | +1              | Invalidate pending state and keep a safe failure code/outcome.                                     |
| Ordinary attempt to failed before any clarification              | None            | Preserve the existing failed-turn revision and replay behavior.                                    |
| Reset or whole-conversation expiration                           | Handle removed  | Invalidate the capability and attempt; new conversations have new identities.                      |
| Invalid/conflicting request, read, duplicate, execution teardown | None            | Do not revive questions or consume another execution.                                              |

Revision is a state version, not a count of completed pairs. Completed turn
revisions strictly increase but may have gaps. Truncation tracks actual dropped
history, independently of lifecycle revisions. The frontend transport accepts
increasing retained turn revisions bounded by the snapshot revision. No new UI
flow is introduced.

Mutations run without awaits on the application's single event loop. The
compare/validate/accept operation completes before a contender can mutate the
entry. Concurrent valid answers accept exactly one. Answer versus cancellation
with the same revision accepts one and rejects the other as stale. Expiration
is checked before acceptance using monotonic time; at the deadline, expiration
wins. Acceptance before the deadline removes the waiting deadline, so a resumed
attempt no longer expires as waiting. Cancellation after acceptance requires
the current revision and latest clarification ID.

Each execution captures the attempt object and its lease. Immediately before
suspension or publication, the store verifies entry ownership, lease, running
status, shutdown state, and absolute lifetime. Reset and cancellation change the
lease or remove the entry before any cleanup awaits. An invalidated execution
can finish internally but cannot publish text, tables, or another clarification.
It keeps its physical execution slot until bounded execution and teardown end.
No replacement attempt can start through a still-busy entry. Different
conversations retain the existing independent execution behavior.

## Continuation and execution resources

The typed `Attempt` contract in
[conversations.py](../../apps/api/app/conversations.py) retains the original
submission, request ID, message, expected revision, question timestamp, accepted
answers keyed by clarification UUID, round, deadline, and publication lease.
Its strict, JSON-only `Continuation` contains a version, execution progress,
retained evidence, pending attachment references, remaining active time,
model/tool allocations, work units, and a reserved private checkpoint reference.
Only validated data crosses this boundary. Callables, tasks, services, database
connections, locks, and live budgets are not accepted continuation values.

The deterministic seam is a `TurnRunner` returning `ClarificationPause` instead
of `ChatResponse`, followed by `control` and `continue_attempt`. The latter
receives a fresh caller-supplied runner and passes it a deep copy of the attempt
plus committed history. It rejects duplicate or competing continuations and
retains neither the runner nor its request context after return. Callers own
fresh execution admission and teardown. It does not rerun the original message
as a new logical submission.

Continuation dispatch also rejects closed admission or a checkpoint cleanup
backlog with `conversation_capacity` before reserving execution or starting the
runner. Rejection preserves the accepted answers, revision, and completed
history so the attempt can be retried when admission is available.

This step deletes the transient wrapper thread after suspension, including
input checkpoints, versions, writes, and blobs. Existing committed threads stay
unchanged. `checkpoint_reference` must be null until the next step registers
checkpoint ownership, restoration, and cleanup. Rejecting non-null references
prevents this contract from implying interrupt-safe graph resumption today.
The next graph adapter must enforce its reported budgets and connect the
accepted data to actual graph progress. Pending attachment references are
private bounded data only; no partial answer or pending attachment enters the
completed transcript.

## Bounds, expiration, cleanup, and restart

| Retained resource or work   | Ceiling                                                                                                                                                                                                                                                                                                  |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Clarification rounds        | 3 per logical attempt; therefore at most 4 execution slices.                                                                                                                                                                                                                                             |
| Questions and choices       | 8 questions, 12 choices per choice question; IDs at most 64 ASCII characters.                                                                                                                                                                                                                            |
| Question and choice text    | 1,000 and 200 characters respectively.                                                                                                                                                                                                                                                                   |
| Answers                     | 8 answer records, 12 selections each, freeform at most 4,000 characters and subject to the lower question limit.                                                                                                                                                                                         |
| Pending clarification       | 16 KiB serialized UTF-8 JSON.                                                                                                                                                                                                                                                                            |
| Continuation                | 32 KiB JSON, at most 32 evidence items and 8 pending attachment references.                                                                                                                                                                                                                              |
| Entire retained attempt     | 64 KiB across public attempt data, continuation, and accumulated accepted answers. Reject oversized answers while leaving questions correctable.                                                                                                                                                         |
| Cumulative active execution | 90 seconds across execution slices; each slice also honors the existing request deadline. Human waiting does not consume this budget.                                                                                                                                                                    |
| Cumulative model/tool work  | Reserve each slice's existing hard ceilings of 10 model stages and 8 tool calls, without refund on pause. At most 40 model stages and 32 tool calls across four slices. Existing two-retry-per-slice policy bounds physical model calls to 48. Continuations cannot replenish allocations or work units. |
| Additional work units       | At most 64, decrement on each suspension; the round bound further limits execution slices.                                                                                                                                                                                                               |
| Waiting                     | 600 seconds per pending round, independently of active execution time. Whole-conversation idle and lifetime limits still apply.                                                                                                                                                                          |
| Control identity records    | At most 32 per conversation. Keep active-attempt records even past their TTL; otherwise prune 1,800 seconds after acceptance. Reject new controls at capacity rather than evict live records. Reset remains available.                                                                                   |

The existing 64-conversation, 10-turn, 20,000-character context, 256 KiB display,
32 MiB global checkpoint, 16 failed-chat-record, idle/lifetime, and 60-second
sweeper bounds continue to apply. New limits are internal `MemoryLimits` defaults;
this step adds no environment settings. The retained-attempt ceiling adds at
most 4 MiB of serialized pending data across 64 conversations, excluding Python
object overhead. The previous deployment RSS measurement does not measure this
new synthetic pending workload.

Waiting expiration drops questions, answers, evidence, attachment references,
and continuation data before reporting `expired`. Failure and cancellation do
the same. Completion retains only the completed response and safe outcome
metadata. A new attempt replaces the terminal attempt summary. Sweeping removes
whole expired conversations and prunes expired control receipts. Cleanup failures
use the existing checkpoint cleanup backlog and block further capacity admission
until deletion succeeds. Reads and duplicate replays extend neither waiting
expiration nor conversation lifetime. Only completed publication refreshes idle
time. An accepted but undispatched continuation remains reserved until it is
continued, cancelled, reset, or the conversation expires.

Duplicate protection lasts only while its bounded records remain. After record
expiry, old requests still cannot resume an invalidated clarification because
IDs, revisions, and attempt ownership no longer match. After the retention
window, clients must not deliberately recycle a submission ID with new content.

Storage remains process-local and single-worker. Restart, reload, crash, or
replacement loses pending attempts, evidence, references, checkpoints, accepted
answers, completed history, and duplicate records together. A fresh process
returns the uniform unavailable response for an old handle. It cannot recover
or reconstruct an uncertain prior outcome. Shutdown joins owned executions and
clears retained entries and saver data; no database migration or durable store
is added.

Transition logs use the existing key/value convention with safe request ID,
status, revision, and round. They contain no questions, answers, evidence,
capabilities, or credentials. The deterministic verification lives in
[test_clarification.py](../../tests/test_clarification.py), with existing
conversation, deadline, response, and table regression suites retained.
