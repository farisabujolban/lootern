"""Bounded, JSON-only clarification and continuation contracts."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

ID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
UUID = Annotated[
    str,
    Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"),
]


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, revalidate_instances="always"
    )


class Choice(StrictModel):
    id: ID
    label: str = Field(min_length=1, max_length=200)


class ClarificationQuestion(StrictModel):
    id: ID
    prompt: str = Field(min_length=1, max_length=1000)
    kind: Literal["single_choice", "multiple_choice", "freeform"]
    required: bool = True
    allow_skip: bool = False
    choices: list[Choice] = Field(default_factory=list, max_length=12)
    min_selections: int = Field(default=1, ge=1, le=12)
    max_selections: int = Field(default=1, ge=1, le=12)
    max_freeform_chars: int = Field(default=1000, ge=1, le=4000)

    @model_validator(mode="after")
    def coherent(self) -> "ClarificationQuestion":
        if self.required and self.allow_skip:
            raise ValueError("Required questions cannot permit skipping.")
        if self.kind == "freeform":
            if self.choices or (self.min_selections, self.max_selections) != (1, 1):
                raise ValueError(
                    "Freeform questions cannot define choices or selection bounds."
                )
        elif not self.choices or len({c.id for c in self.choices}) != len(self.choices):
            raise ValueError("Choice questions need unique choices.")
        elif not 1 <= self.min_selections <= self.max_selections <= len(self.choices):
            raise ValueError("Selection bounds must fit the choices.")
        elif self.kind == "single_choice" and self.max_selections != 1:
            raise ValueError("Single choice requires exactly one selection.")
        return self


class QuestionAnswer(StrictModel):
    question_id: ID
    skipped: bool = False
    choice_ids: list[ID] = Field(default_factory=list, max_length=12)
    text: str | None = Field(default=None, max_length=4000)


class ClarificationRequest(StrictModel):
    conversation_id: UUID
    clarification_id: UUID
    submission_id: UUID
    expected_revision: int = Field(ge=0)


class SubmitClarification(ClarificationRequest):
    answers: list[QuestionAnswer] = Field(max_length=8)


class CancelClarification(ClarificationRequest):
    pass


class PendingClarification(StrictModel):
    id: UUID
    questions: list[ClarificationQuestion] = Field(min_length=1, max_length=8)
    expires_at: str
    round: int = Field(ge=1, le=3)

    @model_validator(mode="after")
    def unique_questions(self) -> "PendingClarification":
        if len({q.id for q in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique.")
        if len(self.model_dump_json().encode()) > 16 * 1024:
            raise ValueError("Clarification exceeds 16 KiB.")
        return self


class RemainingBudgets(StrictModel):
    active_seconds: float = Field(default=90.0, ge=0, le=90)
    model_calls: int = Field(default=40, ge=0, le=40)
    tool_calls: int = Field(default=32, ge=0, le=32)
    work_units: int = Field(default=64, ge=0, le=64)


class Continuation(StrictModel):
    """Private data only. Never store callbacks, services, tasks, or connections."""

    version: Literal[1] = 1
    checkpoint_reference: str | None = Field(default=None, max_length=128)
    progress: dict[str, JsonValue] = Field(default_factory=dict)
    evidence: list[JsonValue] = Field(default_factory=list, max_length=32)
    pending_attachment_references: list[ID] = Field(default_factory=list, max_length=8)
    budgets: RemainingBudgets = Field(default_factory=RemainingBudgets)

    @model_validator(mode="after")
    def bounded(self) -> "Continuation":
        if len(self.model_dump_json().encode()) > 32 * 1024:
            raise ValueError("Continuation exceeds 32 KiB.")
        return self


class ClarificationPause(StrictModel):
    """Private suspension returned by fixtures or the analytical graph adapter."""

    questions: list[ClarificationQuestion] = Field(min_length=1, max_length=8)
    continuation: Continuation = Field(default_factory=Continuation)
    pending: PendingClarification | None = None


AttemptStatus = Literal[
    "running", "awaiting_clarification", "completed", "cancelled", "expired", "failed"
]


class AttemptView(StrictModel):
    attempt_id: UUID
    submission_id: UUID
    request_id: str
    status: AttemptStatus
    message: str = Field(min_length=1, max_length=4000)
    clarification: PendingClarification | None = None
    error_code: str | None = None
    # Public dispatch evidence, computed when taking a snapshot. Acceptance alone
    # does not own an execution slot and must not be mistaken for active work.
    continuation_status: Literal["awaiting_dispatch", "active"] | None = None


class SubmissionOutcome(StrictModel):
    submission_id: UUID
    original_submission_id: UUID
    attempt_id: UUID
    operation: Literal["answer", "cancel"]
    accepted_revision: int
    status: AttemptStatus


def validate_answers(
    pending: PendingClarification, answers: list[QuestionAnswer]
) -> None:
    supplied = {a.question_id: a for a in answers}
    questions = {q.id: q for q in pending.questions}
    if len(supplied) != len(answers) or supplied.keys() - questions.keys():
        raise ValueError("Answers must name unique pending questions.")
    for question in pending.questions:
        answer = supplied.get(question.id)
        if answer is None:
            if question.required:
                raise ValueError("A required answer is missing.")
            continue
        validate_answer(question, answer)


def validate_answer(question: ClarificationQuestion, answer: QuestionAnswer) -> None:
    if answer.skipped:
        if not question.allow_skip or answer.choice_ids or answer.text is not None:
            raise ValueError(
                "This question cannot be skipped or skip contains an answer."
            )
    elif question.kind == "freeform":
        if answer.choice_ids or answer.text is None or not answer.text.strip():
            raise ValueError("A freeform answer needs nonblank text only.")
        if len(answer.text) > question.max_freeform_chars:
            raise ValueError("Freeform answer exceeds the question limit.")
    else:
        selected = set(answer.choice_ids)
        if answer.text is not None or len(selected) != len(answer.choice_ids):
            raise ValueError(
                "Choice answers cannot contain text or duplicate selections."
            )
        if selected - {c.id for c in question.choices}:
            raise ValueError("Unknown choice ID.")
        if not question.min_selections <= len(selected) <= question.max_selections:
            raise ValueError("Selection count is outside the question bounds.")
