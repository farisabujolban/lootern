import type { components } from './generated/api'
import type { Handle, Snapshot } from './api'

export type ClarificationResponse =
    components['schemas']['ClarificationResponse']
export type AnswerRequest = components['schemas']['SubmitClarification']
export type CancelRequest = components['schemas']['CancelClarification']
export type PendingClarification = components['schemas']['PendingClarification']
export type Question = components['schemas']['ClarificationQuestion']
export type Answer = components['schemas']['QuestionAnswer']
type Attempt = components['schemas']['AttemptView']
type Outcome = components['schemas']['SubmissionOutcome']

function invalid(): never {
    throw new Error('The server returned an unexpected clarification response.')
}
function record(value: unknown): Record<string, unknown> {
    if (!value || typeof value !== 'object' || Array.isArray(value)) invalid()
    return value as Record<string, unknown>
}
function string(value: unknown, max = 4000): string {
    if (typeof value !== 'string' || !value.length || [...value].length > max)
        invalid()
    return value
}
function integer(value: unknown, min: number, max: number): number {
    if (
        typeof value !== 'number' ||
        !Number.isSafeInteger(value) ||
        value < min ||
        value > max
    )
        invalid()
    return value
}
function boolean(value: unknown, fallback: boolean): boolean {
    if (value === undefined) return fallback
    if (typeof value !== 'boolean') invalid()
    return value
}
function array(value: unknown, max: number): unknown[] {
    if (!Array.isArray(value) || value.length > max) invalid()
    return value as unknown[]
}
const statuses = [
    'running',
    'awaiting_clarification',
    'completed',
    'cancelled',
    'expired',
    'failed',
] as const
function status(value: unknown): Attempt['status'] {
    if (!statuses.includes(value as Attempt['status'])) invalid()
    return value as Attempt['status']
}
function id(value: unknown): string {
    const result = string(value, 64)
    if (!/^[A-Za-z0-9_-]+$/.test(result)) invalid()
    return result
}
function unique<T>(values: T[], key: (value: T) => string): T[] {
    if (new Set(values.map(key)).size !== values.length) invalid()
    return values
}
export function parsePending(value: unknown): PendingClarification {
    const body = record(value)
    const questions = unique(
        array(body.questions, 8).map((value): Question => {
            const q = record(value)
            if (
                !['single_choice', 'multiple_choice', 'freeform'].includes(
                    String(q.kind),
                )
            )
                invalid()
            const choices = unique(
                array(q.choices ?? [], 12).map((value) => {
                    const choice = record(value)
                    return {
                        id: id(choice.id),
                        label: string(choice.label, 200),
                    }
                }),
                (c) => c.id,
            )
            const required = boolean(q.required, true)
            const allow_skip = boolean(q.allow_skip, false)
            const min_selections = integer(q.min_selections ?? 1, 1, 12)
            const max_selections = integer(
                q.max_selections ?? 1,
                min_selections,
                12,
            )
            if (required && allow_skip) invalid()
            if (
                q.kind === 'freeform'
                    ? choices.length ||
                      min_selections !== 1 ||
                      max_selections !== 1
                    : !choices.length ||
                      max_selections > choices.length ||
                      (q.kind === 'single_choice' && max_selections !== 1)
            )
                invalid()
            return {
                id: id(q.id),
                prompt: string(q.prompt, 1000),
                kind: q.kind as Question['kind'],
                choices,
                required,
                allow_skip,
                min_selections,
                max_selections,
                max_freeform_chars: integer(
                    q.max_freeform_chars ?? 1000,
                    1,
                    4000,
                ),
            }
        }),
        (q) => q.id,
    )
    if (
        !questions.length ||
        !Number.isFinite(Date.parse(string(body.expires_at)))
    )
        invalid()
    const pending = {
        id: string(body.id, 64),
        questions,
        expires_at: String(body.expires_at),
        round: integer(body.round, 1, 3),
    }
    if (new TextEncoder().encode(JSON.stringify(pending)).length > 16384)
        invalid()
    return pending
}
export function parseSnapshotMetadata(
    body: Record<string, unknown>,
): Pick<Snapshot, 'attempt' | 'outcomes'> {
    let attempt: Attempt | null = null
    if (body.attempt != null) {
        const a = record(body.attempt)
        const continuation = a.continuation_status ?? null
        if (
            continuation !== null &&
            continuation !== 'active' &&
            continuation !== 'awaiting_dispatch'
        )
            invalid()
        attempt = {
            attempt_id: string(a.attempt_id),
            submission_id: string(a.submission_id),
            request_id: string(a.request_id),
            status: status(a.status),
            message: string(a.message),
            clarification:
                a.clarification == null ? null : parsePending(a.clarification),
            error_code: a.error_code == null ? null : string(a.error_code),
            continuation_status: continuation,
        }
        if (
            attempt.status === 'awaiting_clarification' &&
            !attempt.clarification
        )
            invalid()
        if (continuation && attempt.status !== 'running') invalid()
    }
    const outcomes = unique(
        array(body.outcomes ?? [], 32).map((value): Outcome => {
            const o = record(value)
            if (o.operation !== 'answer' && o.operation !== 'cancel') invalid()
            return {
                submission_id: string(o.submission_id),
                original_submission_id: string(o.original_submission_id),
                attempt_id: string(o.attempt_id),
                operation: o.operation,
                accepted_revision: integer(
                    o.accepted_revision,
                    0,
                    Number.MAX_SAFE_INTEGER,
                ),
                status: status(o.status),
            }
        }),
        (o) => o.submission_id,
    )
    return { attempt, outcomes }
}
export function parseLifecycle(
    value: unknown,
    handle: Handle,
    submission: string,
    parseSnapshot: (body: unknown) => Snapshot,
): ClarificationResponse {
    const body = record(value)
    const snapshot = parseSnapshot(body.snapshot)
    if (
        body.conversation_id !== handle.conversation_id ||
        snapshot.conversation_id !== handle.conversation_id ||
        body.submission_id !== submission ||
        body.revision !== snapshot.revision
    )
        invalid()
    return {
        request_id: string(body.request_id),
        conversation_id: handle.conversation_id,
        submission_id: submission,
        revision: snapshot.revision,
        snapshot,
    }
}

export function answerError(
    question: Question,
    answer?: Answer,
): string | undefined {
    if (!answer)
        return question.required ? 'Answer this required question.' : undefined
    if (answer.skipped)
        return question.allow_skip &&
            !answer.choice_ids?.length &&
            answer.text == null
            ? undefined
            : 'This question cannot be skipped.'
    if (question.kind === 'freeform') {
        if (answer.choice_ids?.length) return 'Enter text only.'
        if (!answer.text?.trim()) return 'Enter an answer.'
        if ([...answer.text].length > (question.max_freeform_chars ?? 1000))
            return 'Your answer is too long.'
    } else {
        if (answer.text != null) return 'Choose options only.'
        const choices = answer.choice_ids ?? []
        if (
            new Set(choices).size !== choices.length ||
            choices.some((id) => !question.choices?.some((c) => c.id === id))
        )
            return 'Choose valid options.'
        const count = choices.length
        if (
            count < (question.min_selections ?? 1) ||
            count > (question.max_selections ?? 1)
        )
            return `Choose ${question.min_selections ?? 1} to ${question.max_selections ?? 1} options.`
    }
}
