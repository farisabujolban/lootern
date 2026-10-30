"""Provider-free lifecycle fixtures with no live continuation resources."""

import asyncio
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from app.clarification import (
    CancelClarification,
    Choice,
    ClarificationPause,
    ClarificationQuestion,
    Continuation,
    QuestionAnswer,
    SubmitClarification,
)
from app.contracts import AppError, ChatResponse, ClarificationResponse
from app.conversations import DEFAULT_LIMITS, Conversations
from app.factory import create_app
from pydantic import ValidationError

from tests.test_conversations import start, submit


def questions():
    return [
        ClarificationQuestion(
            id="platform",
            prompt="Platform?",
            kind="single_choice",
            choices=[Choice(id="linux", label="Linux"), Choice(id="mac", label="Mac")],
        ),
        ClarificationQuestion(
            id="tags",
            prompt="Tags?",
            kind="multiple_choice",
            required=False,
            allow_skip=True,
            min_selections=1,
            max_selections=2,
            choices=[Choice(id="a", label="A"), Choice(id="b", label="B")],
        ),
        ClarificationQuestion(
            id="detail",
            prompt="Details?",
            kind="freeform",
            required=False,
            max_freeform_chars=4,
        ),
    ]


async def pause(message, history):
    return ClarificationPause(
        questions=questions(),
        continuation=Continuation(
            progress={"next": "prepare"},
            evidence=[{"source": "fixture"}],
            pending_attachment_references=["result1"],
        ),
    )


async def pending(store=None):
    store = store or Conversations()
    identifier, entry = await start(store)
    await submit(store, identifier, entry)
    completed = entry.thread
    response = await submit(store, identifier, entry, "compare", runner=pause)
    assert isinstance(response, ClarificationResponse)
    assert entry.revision == 2 and entry.thread == completed
    assert len(entry.turns) == 1 and not entry.busy and not store.tasks
    assert set(store.saver.storage) == {completed}
    return store, identifier, entry


def body(identifier, entry, answers=None):
    return SubmitClarification(
        conversation_id=identifier,
        clarification_id=entry.attempt.view.clarification.id,
        submission_id=str(uuid4()),
        expected_revision=entry.revision,
        answers=answers
        if answers is not None
        else [QuestionAnswer(question_id="platform", choice_ids=["linux"])],
    )


def cancel(request):
    return CancelClarification(**request.model_dump(exclude={"answers"}))


async def complete(attempt, history):
    assert attempt.view.message == "compare" and attempt.accepted_answers
    assert history == [("hello", "0 prior turns: hello")]
    return ChatResponse(request_id="continuation", answer="Complete", limitations=[])


async def test_full_lifecycle_retrieval_response_loss_and_duplicates():
    store, identifier, entry = await pending()
    original_id = entry.attempt.view.submission_id
    snapshot = store.snapshot(identifier, entry)
    assert snapshot.attempt.status == "awaiting_clarification"
    assert snapshot.attempt.clarification.questions == questions()
    assert "evidence" not in snapshot.model_dump_json()
    assert store.reserve(entry, original_id, "compare", 1).snapshot == snapshot
    request = body(identifier, entry)
    accepted = store.control(entry, request, "answer-http")
    assert accepted.revision == 3 and accepted.snapshot.attempt.status == "running"
    assert accepted.snapshot.outcomes[0].accepted_revision == 3
    assert store.control(entry, request, "response-lost").revision == 3
    assert len(entry.turns) == 1
    result = await store.continue_attempt(identifier, entry, "resumed-http", complete)
    assert result.revision == 4 and result.submission_id == original_id
    assert entry.attempt.view.request_id == "request"
    assert [t.message for t in entry.turns] == ["hello", "compare"]
    assert (
        entry.attempt.view.status == "completed" and not entry.attempt.accepted_answers
    )
    recovered = store.control(entry, request, "lost-completion")
    assert recovered.snapshot.outcomes[0].status == "completed"
    assert recovered.snapshot.turns[-1].answer == "Complete"
    assert store.reserve(entry, original_id, "compare", 1) == result
    with pytest.raises(AppError):
        await store.continue_attempt(identifier, entry, "twice", complete)
    with pytest.raises(AppError) as conflict:
        store.control(entry, request.model_copy(update={"answers": []}), "changed")
    assert conflict.value.code == "submission_conflict"


@pytest.mark.parametrize("idle_elapsed", [1800, 1801])
async def test_idle_expiration_before_continuation_never_starts_runner(idle_elapsed):
    now = [0.0]
    store, identifier, entry = await pending(Conversations(clock=lambda: now[0]))
    store.control(entry, body(identifier, entry), "accepted")
    touched = entry.touched
    turns = list(entry.turns)
    started = False

    async def runner(attempt, history):
        nonlocal started
        started = True
        return await complete(attempt, history)

    # Do not collect: dispatch must enforce expiration before the next sweep.
    now[0] = touched + idle_elapsed
    error = None
    try:
        await store.continue_attempt(identifier, entry, "expired", runner)
    except AppError as exc:
        error = exc

    assert not started
    assert error is not None and error.code == "conversation_unavailable"
    assert identifier not in store.entries
    assert not entry.busy and not store.tasks
    assert entry.touched == touched
    assert entry.turns == turns
    assert not entry.receipts and not entry.attempt.accepted_answers
    assert not entry.attempt.continuation.evidence
    assert not store.saver.storage and not store.saver.writes and not store.saver.blobs


@pytest.mark.parametrize("blocker", ["closed", "cleanup_failure"])
async def test_continuation_admission_rejection_preserves_accepted_attempt(
    monkeypatch, blocker
):
    store, identifier, entry = await pending()
    request = body(identifier, entry)
    store.control(entry, request, "accepted")
    real_delete = store.saver.adelete_thread

    if blocker == "closed":
        store.closed = True
    else:
        other_id, other_entry = await start(store)
        await submit(store, other_id, other_entry)

        async def failed_delete(thread):
            raise RuntimeError("Synthetic cleanup failure")

        monkeypatch.setattr(store.saver, "adelete_thread", failed_delete)
        with pytest.raises(RuntimeError, match="Synthetic cleanup failure"):
            await store.remove(other_id, other_entry)
        assert store.cleanup_backlog

    snapshot = store.snapshot(identifier, entry).model_dump()
    attempt = entry.attempt.model_dump()
    touched, thread = entry.touched, entry.thread
    checkpoint_bytes = store.saver.stored_bytes
    checkpoint_keys = (
        set(store.saver.storage),
        set(store.saver.writes),
        set(store.saver.blobs),
    )
    backlog = set(store.cleanup_backlog)
    started = False

    async def runner(attempt, history):
        nonlocal started
        started = True
        return await complete(attempt, history)

    for _ in range(2):
        with pytest.raises(AppError) as blocked:
            await store.continue_attempt(identifier, entry, "blocked", runner)
        assert blocked.value.code == "conversation_capacity"
        assert not started and not entry.busy and not store.tasks
        assert store.entries[identifier] is entry
        assert store.snapshot(identifier, entry).model_dump() == snapshot
        assert entry.attempt.model_dump() == attempt
        assert (entry.touched, entry.thread) == (touched, thread)
        assert store.saver.stored_bytes == checkpoint_bytes
        assert (
            set(store.saver.storage),
            set(store.saver.writes),
            set(store.saver.blobs),
        ) == checkpoint_keys
        assert store.cleanup_backlog == backlog

    store.closed = False
    monkeypatch.setattr(store.saver, "adelete_thread", real_delete)
    await store.collect()
    assert not store.cleanup_backlog
    result = await store.continue_attempt(identifier, entry, "retry", runner)
    assert started and result.revision == snapshot["revision"] + 1
    assert entry.attempt.view.status == "completed"
    assert entry.receipts[request.submission_id].outcome.status == "completed"
    await store.close()


@pytest.mark.parametrize(
    "answers",
    [
        [],
        [QuestionAnswer(question_id="foreign", text="x")],
        [QuestionAnswer(question_id="platform", choice_ids=["foreign"])],
        [QuestionAnswer(question_id="platform", choice_ids=["linux", "linux"])],
        [QuestionAnswer(question_id="platform", choice_ids=["linux", "mac"])],
        [QuestionAnswer(question_id="platform", skipped=True)],
        [QuestionAnswer(question_id="platform", choice_ids=["linux"], text="text")],
        [QuestionAnswer(question_id="platform", choice_ids=["linux"])] * 2,
        [
            QuestionAnswer(question_id="platform", choice_ids=["linux"]),
            QuestionAnswer(question_id="tags"),
        ],
        [
            QuestionAnswer(question_id="platform", choice_ids=["linux"]),
            QuestionAnswer(question_id="detail", text="longer"),
        ],
        [
            QuestionAnswer(question_id="platform", choice_ids=["linux"]),
            QuestionAnswer(question_id="detail", text="   "),
        ],
        [
            QuestionAnswer(question_id="platform", choice_ids=["linux"]),
            QuestionAnswer(question_id="detail", skipped=True),
        ],
        [
            QuestionAnswer(question_id="platform", choice_ids=["linux"]),
            QuestionAnswer(question_id="tags", skipped=True, choice_ids=["a"]),
        ],
    ],
)
async def test_invalid_answers_correctable_with_same_id(answers):
    store, identifier, entry = await pending()
    request = body(identifier, entry, answers)
    before = store.snapshot(identifier, entry)
    with pytest.raises(AppError) as error:
        store.control(entry, request, "bad")
    assert error.value.code == "invalid_clarification_answers"
    assert store.snapshot(identifier, entry) == before and not entry.receipts
    corrected = body(identifier, entry).model_copy(
        update={"submission_id": request.submission_id}
    )
    assert store.control(entry, corrected, "correct").revision == 3


@pytest.mark.parametrize("selected", [["a", "b"], None])
async def test_valid_freeform_multiple_choice_and_skip(selected):
    store, identifier, entry = await pending()
    request = body(identifier, entry)
    request.answers.extend(
        [
            QuestionAnswer(
                question_id="tags", choice_ids=selected or [], skipped=selected is None
            ),
            QuestionAnswer(question_id="detail", text="four"),
        ]
    )
    store.control(entry, request, "valid")
    assert entry.attempt.accepted_answers[request.clarification_id] == request.answers


async def test_cancellation_duplicate_and_late_publication():
    store, identifier, entry = await pending()
    request = body(identifier, entry)
    store.control(entry, request, "accepted")
    entered, release = asyncio.Event(), asyncio.Event()

    async def late(attempt, history):
        entered.set()
        await release.wait()
        return await complete(attempt, history)

    running = asyncio.create_task(
        store.continue_attempt(identifier, entry, "resume", late)
    )
    await entered.wait()
    cancellation = cancel(body(identifier, entry))
    cancelled = store.control(entry, cancellation, "cancel")
    assert cancelled.revision == 4 and cancelled.snapshot.attempt.status == "cancelled"
    assert store.control(entry, cancellation, "duplicate").revision == 4
    release.set()
    with pytest.raises(AppError) as error:
        await running
    assert error.value.code == "attempt_invalidated"
    assert len(entry.turns) == 1 and len(store.saver.storage) == 1
    assert (
        store.control(entry, request, "reconcile").snapshot.outcomes[0].status
        == "cancelled"
    )


@pytest.mark.parametrize("winner", ["answer", "cancel", "expire"])
async def test_competing_answers_cancellation_and_expiration(winner):
    now = [0.0]
    store, identifier, entry = await pending(Conversations(clock=lambda: now[0]))
    first = body(identifier, entry)
    second = first.model_copy(update={"submission_id": str(uuid4())})
    if winner == "expire":
        now[0] = DEFAULT_LIMITS.waiting_seconds
        await store.collect()
    else:
        store.control(entry, first if winner == "answer" else cancel(first), winner)
    with pytest.raises(AppError) as conflict:
        store.control(entry, second, "loser")
    assert conflict.value.code == "revision_conflict" and entry.revision == 3
    if winner == "expire":
        assert (
            entry.attempt.view.status == "expired"
            and not entry.attempt.continuation.evidence
        )


async def test_concurrent_answers_one_accepted():
    store, identifier, entry = await pending()
    requests = [body(identifier, entry), body(identifier, entry)]

    async def accept(request):
        return store.control(entry, request, "concurrent")

    results = await asyncio.gather(
        *(accept(r) for r in requests), return_exceptions=True
    )
    assert sum(isinstance(r, ClarificationResponse) for r in results) == 1
    assert len(entry.receipts) == 1 and entry.revision == 3
    with pytest.raises(AppError):
        store.reserve(entry, str(uuid4()), "competing chat", 3)


async def test_reset_during_resumed_execution_fences_results():
    store, identifier, entry = await pending()
    store.control(entry, body(identifier, entry), "accepted")
    entered, release = asyncio.Event(), asyncio.Event()

    async def late(attempt, history):
        entered.set()
        await release.wait()
        return await complete(attempt, history)

    task = asyncio.create_task(
        store.continue_attempt(identifier, entry, "resume", late)
    )
    await entered.wait()
    await store.remove(identifier, entry)
    release.set()
    with pytest.raises(AppError):
        await task
    assert identifier not in store.entries and not store.saver.storage


async def test_failure_cleanup_restart_and_waiting_not_active_time():
    now = [0.0]
    store, identifier, entry = await pending(Conversations(clock=lambda: now[0]))
    remaining = entry.attempt.continuation.budgets.active_seconds
    now[0] = 500
    assert store.snapshot(identifier, entry).attempt.status == "awaiting_clarification"
    assert entry.attempt.continuation.budgets.active_seconds == remaining
    store.control(entry, body(identifier, entry), "accepted")

    async def failure(attempt, history):
        raise AppError("fixture_failure", "Synthetic failure", 502)

    with pytest.raises(AppError):
        await store.continue_attempt(identifier, entry, "failure", failure)
    assert entry.attempt.view.status == "failed" and entry.revision == 4
    assert len(entry.turns) == 1 and len(store.saver.storage) == 1
    assert not entry.attempt.continuation.evidence
    now[0] = 1800
    await store.collect()
    assert not store.entries and not store.saver.storage
    with pytest.raises(AppError):
        await Conversations().authorize(identifier, "Bearer lost")


async def test_round_attempt_and_receipt_bounds():
    store, identifier, entry = await pending()

    async def again(attempt, history):
        return ClarificationPause(
            questions=questions(), continuation=attempt.continuation
        )

    ids = []
    for _ in range(2):
        request = body(identifier, entry)
        ids.append(request.clarification_id)
        store.control(entry, request, "accept")
        await store.continue_attempt(identifier, entry, "again", again)
    assert entry.attempt.rounds == 3
    assert len(set(ids + [entry.attempt.view.clarification.id])) == 3
    store.control(entry, body(identifier, entry), "accept")
    with pytest.raises(AppError) as error:
        await store.continue_attempt(identifier, entry, "too-many", again)
    assert (
        error.value.code == "clarification_limit"
        and entry.attempt.view.status == "failed"
    )
    assert len(entry.turns) == 1
    store2, identifier2, entry2 = await pending()
    store2.limits = replace(DEFAULT_LIMITS, attempt_bytes=100)
    with pytest.raises(AppError):
        store2.control(entry2, body(identifier2, entry2), "large")
    assert entry2.attempt.view.status == "awaiting_clarification"
    store2.limits = replace(DEFAULT_LIMITS, max_outcomes=1)
    store2.control(entry2, body(identifier2, entry2), "one")
    with pytest.raises(AppError) as capacity:
        store2.control(entry2, cancel(body(identifier2, entry2)), "two")
    assert capacity.value.code == "conversation_capacity"


def test_contract_bounds_reject_resources_and_oversized_payloads():
    with pytest.raises(ValidationError):
        Continuation.model_validate({"progress": {"callback": lambda: None}})
    with pytest.raises(ValidationError):
        Continuation(evidence=["x" * 32768])
    with pytest.raises(ValidationError):
        ClarificationQuestion(id="bad", kind="single_choice", prompt="?", choices=[])
    with pytest.raises(ValidationError):
        ClarificationQuestion(id="bad", kind="freeform", prompt="?", allow_skip=True)


async def test_http_authorization_wrong_question_refresh_and_reset():
    app = create_app(memory_enabled=True)
    store = app.state.conversations
    created = await store.create()
    identifier = created["conversation_id"]
    headers = {"Authorization": "Bearer " + created["capability"]}
    entry = await store.authorize(identifier, headers["Authorization"])
    await submit(store, identifier, entry, runner=pause)
    request = body(identifier, entry)
    path = f"/api/conversations/{identifier}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            await client.post(
                path + "/clarification/answers", json=request.model_dump()
            )
        ).status_code == 404
        wrong = request.model_copy(update={"clarification_id": str(uuid4())})
        rejected = await client.post(
            path + "/clarification/answers", json=wrong.model_dump(), headers=headers
        )
        assert rejected.status_code == 409
        snapshot = await client.get(path, headers=headers)
        assert (
            snapshot.json()["attempt"]["clarification"]["id"]
            == request.clarification_id
        )
        assert snapshot.headers["Cache-Control"] == "no-store"
        accepted = await client.post(
            path + "/clarification/answers", json=request.model_dump(), headers=headers
        )
        assert accepted.json()["snapshot"]["attempt"]["status"] == "running"
        assert not entry.busy and not store.tasks
        replay = await client.post(
            path + "/clarification/answers", json=request.model_dump(), headers=headers
        )
        assert replay.json()["revision"] == accepted.json()["revision"]
        assert (await client.delete(path, headers=headers)).status_code == 204
        assert (await client.get(path, headers=headers)).status_code == 404
    await store.close()


async def test_receipt_ttl_does_not_remove_active_attempt_protection():
    now = [0.0]
    store, identifier, entry = await pending(
        Conversations(
            clock=lambda: now[0], limits=replace(DEFAULT_LIMITS, outcome_seconds=1)
        )
    )
    request = body(identifier, entry)
    store.control(entry, request, "accepted")
    now[0] = 2
    await store.collect()
    assert request.submission_id in entry.receipts
    store.control(entry, cancel(body(identifier, entry)), "cancel")
    await store.collect()
    assert request.submission_id not in entry.receipts
    with pytest.raises(AppError) as stale:
        store.control(entry, request, "too-old")
    assert stale.value.code == "revision_conflict"


async def test_old_questions_cannot_be_replaced_or_used_in_another_conversation():
    store, identifier, entry = await pending()
    request = body(identifier, entry)
    other, other_entry = await start(store)
    with pytest.raises(AppError):
        store.control(other_entry, request, "foreign")
    with pytest.raises(AppError):
        store.control(
            entry, request.model_copy(update={"conversation_id": other}), "foreign"
        )
    store.control(entry, request, "accepted")

    async def again(attempt, history):
        return ClarificationPause(
            questions=questions(), continuation=attempt.continuation
        )

    await store.continue_attempt(identifier, entry, "replacement", again)
    with pytest.raises(AppError) as wrong:
        store.control(
            entry,
            request.model_copy(
                update={
                    "submission_id": str(uuid4()),
                    "expected_revision": entry.revision,
                }
            ),
            "old-questions",
        )
    assert wrong.value.code == "clarification_conflict"
    with pytest.raises(AppError) as reused:
        store.reserve(
            entry, request.submission_id, "different operation", entry.revision
        )
    assert reused.value.code == "submission_conflict"


async def test_pending_cleanup_failure_is_reclaimed_and_reset_discards_evidence(
    monkeypatch,
):
    store = Conversations()
    identifier, entry = await start(store)
    real = store.saver.adelete_thread

    async def failed(thread):
        raise RuntimeError("cleanup fixture")

    monkeypatch.setattr(store.saver, "adelete_thread", failed)
    with pytest.raises(RuntimeError):
        await submit(store, identifier, entry, runner=pause)
    assert (
        store.cleanup_backlog and entry.attempt.view.status == "awaiting_clarification"
    )
    with pytest.raises(AppError) as blocked:
        store.control(entry, body(identifier, entry), "blocked")
    assert blocked.value.code == "conversation_capacity"
    monkeypatch.setattr(store.saver, "adelete_thread", real)
    await store.collect()
    assert not store.cleanup_backlog and not store.saver.storage
    await store.remove(identifier, entry)
    assert not entry.attempt.continuation.evidence and not entry.receipts


async def test_cumulative_budget_and_payload_limits_preserve_completed_history():
    store, identifier, entry = await pending()
    initial = entry.attempt.continuation.budgets.model_dump()
    assert initial["model_calls"] == 30 and initial["tool_calls"] == 24
    request = body(identifier, entry)
    store.control(entry, request, "accepted")

    async def replenish(attempt, history):
        return await pause("ignored", history)

    with pytest.raises(AppError) as budget:
        await store.continue_attempt(identifier, entry, "illegal-refill", replenish)
    assert budget.value.code == "invalid_continuation" and len(entry.turns) == 1
    store2, identifier2, entry2 = await pending()
    store2.control(entry2, body(identifier2, entry2), "accepted")

    async def huge(attempt, history):
        choices = [Choice(id=f"c{i}", label="x" * 200) for i in range(12)]
        return ClarificationPause(
            questions=[
                ClarificationQuestion(
                    id=f"q{i}", prompt="x" * 1000, kind="single_choice", choices=choices
                )
                for i in range(8)
            ],
            continuation=attempt.continuation,
        )

    with pytest.raises(AppError):
        await store2.continue_attempt(identifier2, entry2, "oversized", huge)
    assert entry2.attempt.view.status == "failed" and len(entry2.turns) == 1


async def test_completion_after_clarification_does_not_imply_truncated_history():
    store, identifier, entry = await pending()
    store.control(entry, body(identifier, entry), "accepted")
    await store.continue_attempt(identifier, entry, "complete", complete)
    snapshot = store.snapshot(identifier, entry)
    assert [turn.revision for turn in snapshot.turns] == [1, 4]
    assert not snapshot.context_truncated and not snapshot.turns[-1].context_truncated
    assert snapshot.retained_from_revision == 1


async def test_http_pause_replay_releases_execution_slot_and_logs_only_metadata(
    monkeypatch, caplog
):
    app = create_app(memory_enabled=True)
    store = app.state.conversations
    original = store.execute

    async def fixture(
        identifier, entry, submission, message, revision, request_id, runner, **kwargs
    ):
        return await original(
            identifier,
            entry,
            submission,
            message,
            revision,
            request_id,
            pause,
            **kwargs,
        )

    monkeypatch.setattr(store, "execute", fixture)
    caplog.set_level("INFO", logger="app.conversations")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = (await client.post("/api/conversations", json={})).json()
        headers = {"Authorization": "Bearer " + created["capability"]}
        request = {
            "conversation_id": created["conversation_id"],
            "submission_id": str(uuid4()),
            "message": "secret-user-content",
            "expected_revision": 0,
        }
        response = await client.post("/api/chat", json=request, headers=headers)
        assert (
            response.status_code == 200
            and response.json()["snapshot"]["attempt"]["status"]
            == "awaiting_clarification"
        )
        assert app.state.admission.active_runs == 0
        assert not store.tasks and not store.entries[created["conversation_id"]].busy
        replay = await client.post("/api/chat", json=request, headers=headers)
        assert replay.json() == response.json()
        assert (
            "secret-user-content" not in caplog.text
            and created["capability"] not in caplog.text
        )
        assert "conversation_transition" in caplog.text
    await store.close()


async def test_restart_loses_pending_attempt_and_accepted_answer_records():
    store = Conversations()
    created = await store.create()
    identifier = created["conversation_id"]
    authorization = "Bearer " + created["capability"]
    entry = await store.authorize(identifier, authorization)
    await submit(store, identifier, entry, runner=pause)
    fresh = Conversations()
    with pytest.raises(AppError) as missing:
        await fresh.authorize(identifier, authorization)
    assert missing.value.code == "conversation_unavailable"
    store.control(entry, body(identifier, entry), "accepted")
    assert entry.attempt is not None
    assert entry.receipts and entry.attempt.accepted_answers
    with pytest.raises(AppError):
        await fresh.authorize(identifier, authorization)
    await store.close()
    assert not store.entries and not store.saver.storage and not store.tasks


async def test_accepted_answer_wins_before_waiting_deadline_and_cancel_identity_conflicts():
    now = [0.0]
    store, identifier, entry = await pending(Conversations(clock=lambda: now[0]))
    now[0] = DEFAULT_LIMITS.waiting_seconds - 1
    accepted = body(identifier, entry)
    store.control(entry, accepted, "accepted")
    now[0] += 2
    await store.collect()
    assert entry.attempt.view.status == "running"
    cancelled = cancel(body(identifier, entry))
    store.control(entry, cancelled, "cancel")
    with pytest.raises(AppError) as conflict:
        store.control(
            entry,
            cancelled.model_copy(update={"expected_revision": entry.revision}),
            "reused",
        )
    assert conflict.value.code == "submission_conflict"
    assert (
        store.control(entry, accepted, "reconcile").snapshot.outcomes[0].status
        == "cancelled"
    )
