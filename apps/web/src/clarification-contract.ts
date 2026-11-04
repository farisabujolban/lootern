import { z } from 'zod'
import type { components } from './generated/api'
import type { Handle, Snapshot } from './api'

export type ClarificationResponse =
    components['schemas']['ClarificationResponse']

export type AnswerRequest = components['schemas']['SubmitClarification']

export type CancelRequest = components['schemas']['CancelClarification']

export type PendingClarification = components['schemas']['PendingClarification']

export type Question = components['schemas']['ClarificationQuestion']

export type Answer = components['schemas']['QuestionAnswer']

// Wrap a boundary schema so invalid external data keeps the existing UI error.
export function contractSchema<T>(schema: z.ZodType<T>, message: string) {
    return z.unknown().transform((value) => {
        const parsed = schema.safeParse(value)

        if (!parsed.success) throw new Error(message)

        return parsed.data
    })
}

const invalidMessage =
    'The server returned an unexpected clarification response.'

const text = (max = 4000) =>
    z.string().refine((value) => value.length > 0 && [...value].length <= max)

const integer = (min: number, max: number) =>
    z
        .number()
        .refine(
            (value) =>
                Number.isSafeInteger(value) && value >= min && value <= max,
        )

const identifier = text(64).refine((value) => /^[A-Za-z0-9_-]+$/.test(value))

const status = z.enum([
    'running',
    'awaiting_clarification',
    'completed',
    'cancelled',
    'expired',
    'failed',
])

const choice = z.object({ id: identifier, label: text(200) })

const question = z
    .object({
        id: identifier,
        prompt: text(1000),
        kind: z.enum(['single_choice', 'multiple_choice', 'freeform']),
        choices: z
            .array(choice)
            .max(12)
            .nullish()
            .transform((value) => value ?? []),
        required: z.boolean().default(true),
        allow_skip: z.boolean().default(false),
        min_selections: integer(1, 12)
            .nullish()
            .transform((value) => value ?? 1),
        max_selections: integer(1, 12)
            .nullish()
            .transform((value) => value ?? 1),
        max_freeform_chars: integer(1, 4000)
            .nullish()
            .transform((value) => value ?? 1000),
    })
    .refine((q) => {
        if (
            new Set(q.choices.map((c) => c.id)).size !== q.choices.length ||
            (q.required && q.allow_skip) ||
            q.max_selections < q.min_selections
        )
            return false

        return q.kind === 'freeform'
            ? q.choices.length === 0 &&
                  q.min_selections === 1 &&
                  q.max_selections === 1
            : q.choices.length > 0 &&
                  q.max_selections <= q.choices.length &&
                  (q.kind !== 'single_choice' || q.max_selections === 1)
    })

export const pendingSchema = contractSchema(
    z
        .object({
            id: text(64),
            questions: z
                .array(question)
                .min(1)
                .max(8)
                .refine(
                    (questions) =>
                        new Set(questions.map((q) => q.id)).size ===
                        questions.length,
                ),
            expires_at: text().refine((value) =>
                Number.isFinite(Date.parse(value)),
            ),
            round: integer(1, 3),
        })
        .refine(
            (value) =>
                new TextEncoder().encode(JSON.stringify(value)).length <= 16384,
        ),
    invalidMessage,
)

export const parsePending = pendingSchema.parse.bind(pendingSchema)

export const snapshotMetadataSchema = z.object({
    attempt: z
        .object({
            attempt_id: text(),
            submission_id: text(),
            request_id: text(),
            status,
            message: text(),
            clarification: pendingSchema
                .nullish()
                .transform((value) => value ?? null),
            error_code: text()
                .nullish()
                .transform((value) => value ?? null),
            continuation_status: z
                .enum(['active', 'awaiting_dispatch'])
                .nullish()
                .transform((value) => value ?? null),
        })
        .refine(
            (attempt) =>
                (attempt.status !== 'awaiting_clarification' ||
                    attempt.clarification !== null) &&
                (!attempt.continuation_status || attempt.status === 'running'),
        )
        .nullish()
        .transform((value) => value ?? null),
    outcomes: z
        .array(
            z.object({
                submission_id: text(),
                original_submission_id: text(),
                attempt_id: text(),
                operation: z.enum(['answer', 'cancel']),
                accepted_revision: integer(0, Number.MAX_SAFE_INTEGER),
                status,
            }),
        )
        .max(32)
        .nullish()
        .transform((value) => value ?? [])
        .refine(
            (outcomes) =>
                new Set(outcomes.map((o) => o.submission_id)).size ===
                outcomes.length,
        ),
})

export function lifecycleSchema(
    handle: Handle,
    submission: string,
    snapshot: z.ZodType<Snapshot>,
) {
    return z
        .object({
            request_id: text(),
            conversation_id: z.literal(handle.conversation_id),
            submission_id: z.literal(submission),
            revision: z.number(),
            snapshot,
        })
        .refine(
            (value) =>
                value.snapshot.conversation_id === handle.conversation_id &&
                value.revision === value.snapshot.revision,
        )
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
