import { z } from 'zod'
import {
    contractSchema,
    lifecycleSchema,
    snapshotMetadataSchema,
} from './clarification-contract.ts'
import type {
    ClarificationResponse,
    AnswerRequest,
    CancelRequest,
} from './clarification-contract.ts'
import type { operations } from './generated/api'

type ChatRequest =
    operations['chat']['requestBody']['content']['application/json']

export type ThinkingLevel = NonNullable<ChatRequest['thinking_level']>

export type ChatResponse = Extract<
    operations['chat']['responses'][200]['content']['application/json'],
    { answer: string }
>

export type TableAttachment = NonNullable<ChatResponse['tables']>[number]

export class RequestError extends Error {
    code: string
    retryable: boolean
    provider_status?: number
    retryAfter?: number
    constructor(
        message: string,
        code: string,
        retryable: boolean,
        providerStatus?: number,
        retryAfter?: number,
    ) {
        super(message)
        this.code = code
        this.retryable = retryable
        this.retryAfter = retryAfter
        this.provider_status = providerStatus
    }
}

export type Handle = { conversation_id: string; capability: string }

export type Snapshot =
    operations['getConversation']['responses'][200]['content']['application/json']

export type PendingSubmission = {
    submission_id: string
    expected_revision: number
    message: string
    thinking_level?: ThinkingLevel
}

const responseMessage = 'The server returned an unexpected response.'

const revisionSchema = z
    .number()
    .refine((value) => Number.isSafeInteger(value) && value >= 0)

const timestampSchema = z
    .string()
    .refine((value) => Number.isFinite(Date.parse(value)))

const cellSchema = z.union([
    z.string(),
    z.boolean(),
    z
        .number()
        .refine(
            (value) =>
                Number.isFinite(value) &&
                (!Number.isInteger(value) || Number.isSafeInteger(value)),
        ),
    z.null(),
])

const columnSchema = z.strictObject({
    key: z.string().regex(/^[A-Za-z_][A-Za-z0-9_]{0,63}$/),
    label: z.string().min(1).max(200),
    format: z.enum(['text', 'number', 'boolean']).default('text'),
})

const rowCellsSchema = z.record(z.string(), cellSchema)

// Zod records strip __proto__. Validate that cell separately and retain the
// original JSON row so column matching sees every own key.
const rowSchema = z.custom<TableAttachment['rows'][number]>((value) => {
    if (!rowCellsSchema.safeParse(value).success) return false

    const prototypeCell = Object.getOwnPropertyDescriptor(value, '__proto__')

    return (
        prototypeCell === undefined ||
        cellSchema.safeParse(prototypeCell.value).success
    )
})

const tableSchema = z
    .object({
        id: z.string().min(1).max(100),
        title: z.string().min(1).max(200).nullish(),
        columns: z.array(columnSchema).min(1).max(32),
        rows: z.array(rowSchema).max(50),
        metadata: z.object({ query_truncated: z.boolean() }),
    })
    .refine((table) => {
        const keys = new Set(table.columns.map((column) => column.key))

        if (keys.size !== table.columns.length) return false

        return table.rows.every(
            (row) =>
                Object.keys(row).length === keys.size &&
                Object.keys(row).every((key) => keys.has(key)) &&
                table.columns.every((column) => {
                    const cell = row[column.key]

                    return (
                        cell === null ||
                        column.format === 'text' ||
                        (column.format === 'number'
                            ? z.number().safeParse(cell).success
                            : z.boolean().safeParse(cell).success)
                    )
                }),
        )
    })

// Count original compact UTF-8 JSON before schemas strip extra fields. The server
// uses RFC 8785, whose key ordering does not change the byte count.
const tablesSchema = contractSchema(
    z
        .array(z.unknown())
        .max(8)
        .refine(
            (value) =>
                new TextEncoder().encode(JSON.stringify(value)).length <= 65536,
        )
        .pipe(
            z
                .array(tableSchema)
                .refine(
                    (tables) =>
                        new Set(tables.map((table) => table.id)).size ===
                        tables.length,
                ),
        )
        .default([]),
    'The server returned an unexpected table attachment.',
)

const toolActivitySchema = z
    .array(
        z.object({
            name: z.enum([
                'get_database_schema',
                'search_games',
                'search_documents',
                'execute_sql',
                'display_table',
                'unknown_tool',
            ]),
            status: z.enum(['success', 'error']),
            summary: z.string(),
            details: z.string().default(''),
        }),
    )
    .max(8)
    .default([])

const chatFields = {
    request_id: z.string(),
    answer: z.string(),
    limitations: z.array(z.string()),
    tool_calls: toolActivitySchema,
    tables: tablesSchema.prefault([]),
}

const conversationFields = {
    conversation_id: z.string(),
    submission_id: z.string(),
    revision: revisionSchema,
    question_at: timestampSchema,
    answer_at: timestampSchema,
    context_truncated: z.boolean(),
    retained_from_revision: revisionSchema,
}

const conversationChatSchema = z.object({
    ...chatFields,
    ...conversationFields,
})

const independentChatSchema = z
    .object({ ...chatFields, conversation_id: z.null().optional() })
    .transform(({ conversation_id, ...result }) => {
        void conversation_id

        return result
    })

const chatSchema = z.union([conversationChatSchema, independentChatSchema])

const turnSchema = z.object({
    ...chatFields,
    ...conversationFields,
    message: z.string(),
})

const snapshotSchema = contractSchema(
    z
        .object({
            conversation_id: z.string(),
            revision: revisionSchema,
            turns: z.array(turnSchema).max(10),
            expires_at: timestampSchema,
            context_truncated: z.boolean(),
            retained_from_revision: revisionSchema,
            ...snapshotMetadataSchema.shape,
        })
        .refine((snapshot) =>
            snapshot.turns.every(
                (turn, index) =>
                    turn.conversation_id === snapshot.conversation_id &&
                    turn.revision >= 1 &&
                    turn.revision <= snapshot.revision &&
                    (index === 0 ||
                        turn.revision > snapshot.turns[index - 1].revision),
            ),
        ),
    responseMessage,
)

export const parseSnapshot = snapshotSchema.parse.bind(snapshotSchema)

export const apiErrorSchema = z.object({
    request_id: z.string(),
    error: z.object({
        code: z.string(),
        message: z.string(),
        retryable: z.boolean(),
        provider_status: z
            .number()
            .int()
            .min(400)
            .max(599)
            .optional()
            .catch(undefined),
    }),
})

type RequestBody =
    ChatRequest | AnswerRequest | CancelRequest | Record<string, never>

async function request<T>(
    path: string,
    method: string,
    schema: z.ZodType<T>,
    body?: RequestBody,
    handle?: Handle,
): Promise<T> {
    const headers: HeadersInit = { 'Content-Type': 'application/json' }

    if (handle) headers.Authorization = `Bearer ${handle.capability}`

    const options: RequestInit = {
        method,
        signal: AbortSignal.timeout(70_000),
        headers,
    }

    if (body !== undefined) options.body = JSON.stringify(body)
    const response = await fetch(path, options)

    if (response.status === 204) return schema.parse(null)
    const data: unknown = await response.json()

    if (!response.ok) {
        const parsed = apiErrorSchema.safeParse(data)
        const error = parsed.success ? parsed.data.error : undefined
        throw new RequestError(
            error?.message ?? 'The server could not complete the request.',
            error?.code ?? 'unexpected_response',
            error?.retryable ?? false,
            error?.provider_status,
            /^\d+$/.test(response.headers.get('Retry-After') ?? '')
                ? Number(response.headers.get('Retry-After'))
                : undefined,
        )
    }

    return schema.parse(data)
}

export function sendMessage(message: string): Promise<ChatResponse>
export function sendMessage(
    message: string,
    handle: Handle | undefined,
    pending: PendingSubmission | undefined,
    thinkingLevel?: ThinkingLevel,
): Promise<ChatResponse | ClarificationResponse>
export async function sendMessage(
    message: string,
    handle?: Handle,
    pending?: PendingSubmission,
    thinkingLevel?: ThinkingLevel,
): Promise<ChatResponse | ClarificationResponse> {
    const level = pending?.thinking_level ?? thinkingLevel
    const thinking = level && level !== 'low' ? { thinking_level: level } : {}

    const body: ChatRequest =
        handle && pending
            ? {
                  message,
                  ...thinking,
                  supports_clarification: true,
                  conversation_id: handle.conversation_id,
                  submission_id: pending.submission_id,
                  expected_revision: pending.expected_revision,
              }
            : { message, history: [], ...thinking }

    // The presence of a snapshot selects the lifecycle contract, even if other
    // fields happen to resemble an answer.
    const completed = z
        .object({ snapshot: z.never().optional() })
        .passthrough()
        .pipe(chatSchema)

    const schema =
        handle && pending
            ? z.union([
                  completed,
                  lifecycleSchema(
                      handle,
                      pending.submission_id,
                      snapshotSchema,
                  ),
              ])
            : completed

    const result: ChatResponse | ClarificationResponse = await request(
        '/api/chat',
        'POST',
        contractSchema(schema, responseMessage),
        body,
        handle,
    )

    if ('snapshot' in result) return result

    if (
        handle &&
        (!pending ||
            !result.submission_id ||
            result.conversation_id !== handle.conversation_id ||
            result.submission_id !== pending?.submission_id ||
            (result.revision ?? -1) <= pending.expected_revision ||
            !result.question_at ||
            !result.answer_at)
    )
        throw new Error(responseMessage)

    return result
}

export async function createConversation(): Promise<{
    handle: Handle
    snapshot: Snapshot
}> {
    const schema = z
        .object({ capability: z.string() })
        .passthrough()
        .transform((body) => ({
            handle: {
                conversation_id: parseSnapshot(body).conversation_id,
                capability: body.capability,
            },
            snapshot: parseSnapshot(body),
        }))

    return request(
        '/api/conversations',
        'POST',
        contractSchema(schema, responseMessage),
        {},
    )
}

export async function getConversation(handle: Handle): Promise<Snapshot> {
    const snapshot = await request(
        `/api/conversations/${encodeURIComponent(handle.conversation_id)}`,
        'GET',
        snapshotSchema,
        undefined,
        handle,
    )

    if (snapshot.conversation_id !== handle.conversation_id)
        throw new Error('Unexpected conversation identity.')

    return snapshot
}

export async function deleteConversation(handle: Handle): Promise<void> {
    await request(
        `/api/conversations/${encodeURIComponent(handle.conversation_id)}`,
        'DELETE',
        z.null(),
        undefined,
        handle,
    )
}

export async function submitClarification(
    handle: Handle,
    body: AnswerRequest,
): Promise<Snapshot> {
    return (
        await request(
            `/api/conversations/${encodeURIComponent(handle.conversation_id)}/clarification/answers`,
            'POST',
            lifecycleSchema(handle, body.submission_id, snapshotSchema),
            body,
            handle,
        )
    ).snapshot
}

export async function cancelClarification(
    handle: Handle,
    body: CancelRequest,
): Promise<Snapshot> {
    return (
        await request(
            `/api/conversations/${encodeURIComponent(handle.conversation_id)}/clarification/cancel`,
            'POST',
            lifecycleSchema(handle, body.submission_id, snapshotSchema),
            body,
            handle,
        )
    ).snapshot
}
