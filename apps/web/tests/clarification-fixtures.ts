import type { Snapshot, Handle } from '../src/api'
import type {
    AnswerRequest,
    PendingClarification,
} from '../src/clarification-contract'

export const handle: Handle = {
    conversation_id: '11111111-1111-4111-8111-111111111111',
    capability: 'test-secret',
}

export const pending: PendingClarification = {
    id: '22222222-2222-4222-8222-222222222222',
    expires_at: '2099-10-30T12:00:00Z',
    round: 1,
    questions: [
        {
            id: 'platform',
            prompt: 'Which platform?',
            kind: 'single_choice',
            required: true,
            choices: [
                { id: 'linux-id', label: 'Linux' },
                { id: 'mac-id', label: 'Mac' },
            ],
        },
        {
            id: 'tags',
            prompt: 'Which tags?',
            kind: 'multiple_choice',
            required: true,
            min_selections: 2,
            max_selections: 2,
            choices: [
                { id: 'a', label: 'Action' },
                { id: 'b', label: 'Adventure' },
                { id: 'c', label: 'Casual' },
            ],
        },
        {
            id: 'detail',
            prompt: 'Any details?',
            kind: 'freeform',
            required: true,
            max_freeform_chars: 10,
        },
        {
            id: 'optional',
            prompt: 'Any constraints?',
            kind: 'freeform',
            required: false,
            allow_skip: true,
        },
    ],
}

export const waiting: Snapshot = {
    conversation_id: handle.conversation_id,
    revision: 1,
    expires_at: '2099-10-30T13:00:00Z',
    turns: [],
    context_truncated: false,
    retained_from_revision: 1,
    attempt: {
        attempt_id: '33333333-3333-4333-8333-333333333333',
        submission_id: '44444444-4444-4444-8444-444444444444',
        request_id: 'original',
        status: 'awaiting_clarification',
        message: 'Compare games',
        clarification: pending,
        continuation_status: null,
    },
    outcomes: [],
}

export const request: AnswerRequest = {
    conversation_id: handle.conversation_id,
    clarification_id: pending.id,
    submission_id: '55555555-5555-4555-8555-555555555555',
    expected_revision: 1,
    answers: [
        {
            question_id: 'platform',
            choice_ids: ['linux-id'],
            text: null,
            skipped: false,
        },
        {
            question_id: 'tags',
            choice_ids: ['b', 'a'],
            text: null,
            skipped: false,
        },
        {
            question_id: 'detail',
            text: 'short',
            choice_ids: [],
            skipped: false,
        },
        { question_id: 'optional', skipped: true, choice_ids: [], text: null },
    ],
}

export const control = {
    operation: 'answer' as const,
    request,
    pending,
    original: waiting.attempt!.submission_id,
    accepted: false,
}

export function accepted(
    continuation: 'active' | 'awaiting_dispatch' = 'awaiting_dispatch',
    id = request.submission_id,
): Snapshot {
    return {
        ...waiting,
        revision: 2,
        attempt: {
            ...waiting.attempt!,
            status: 'running',
            continuation_status: continuation,
        },
        outcomes: [
            {
                submission_id: id,
                original_submission_id: control.original,
                attempt_id: waiting.attempt!.attempt_id,
                operation: 'answer',
                accepted_revision: 2,
                status: 'running',
            },
        ],
    }
}

export function completed(id = request.submission_id): Snapshot {
    return {
        ...accepted('active', id),
        revision: 3,
        attempt: {
            ...waiting.attempt!,
            status: 'completed',
            clarification: null,
            continuation_status: null,
        },
        outcomes: [
            { ...accepted('active', id).outcomes![0], status: 'completed' },
        ],
        turns: [
            {
                conversation_id: handle.conversation_id,
                submission_id: control.original,
                message: 'Compare games',
                request_id: 'complete',
                context_truncated: false,
                retained_from_revision: 1,
                revision: 3,
                question_at: '2026-10-30T12:00:00Z',
                answer_at: '2026-10-30T12:00:01Z',
                answer: 'Completed comparison.',
                limitations: [],
                tables: [
                    {
                        id: 'table',
                        columns: [
                            { key: 'title', label: 'Game', format: 'text' },
                        ],
                        rows: [{ title: 'Fixture game' }],
                        metadata: { query_truncated: false },
                    },
                ],
            },
        ],
    }
}
