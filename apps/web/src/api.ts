import {
    parseLifecycle,
    parseSnapshotMetadata,
} from './clarification-contract.ts'
import type {
    ClarificationResponse,
    AnswerRequest,
    CancelRequest,
} from './clarification-contract.ts'
import type { operations } from './generated/api'

type ChatRequest =
    operations['chat']['requestBody']['content']['application/json']
export type ChatResponse = Extract<
    operations['chat']['responses'][200]['content']['application/json'],
    { answer: string }
>
export type TableAttachment = NonNullable<ChatResponse['tables']>[number]

type ApiError =
    operations['chat']['responses'][429]['content']['application/json']

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null
}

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
}

async function request(
    path: string,
    method: string,
    body?: unknown,
    handle?: Handle,
): Promise<unknown> {
    const response = await fetch(path, {
        method,
        signal: AbortSignal.timeout(70_000),
        headers: {
            'Content-Type': 'application/json',
            ...(handle ? { Authorization: `Bearer ${handle.capability}` } : {}),
        },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
    if (response.status === 204) return null
    const data: unknown = await response.json()
    if (!response.ok) {
        const error = parseApiError(data)
        throw new RequestError(
            error?.error.message ??
                'The server could not complete the request.',
            error?.error.code ?? 'unexpected_response',
            error?.error.retryable ?? false,
            error?.error.provider_status ?? undefined,
            /^\d+$/.test(response.headers.get('Retry-After') ?? '')
                ? Number(response.headers.get('Retry-After'))
                : undefined,
        )
    }
    return data
}

export function sendMessage(message: string): Promise<ChatResponse>
export function sendMessage(
    message: string,
    handle: Handle | undefined,
    pending: PendingSubmission | undefined,
): Promise<ChatResponse | ClarificationResponse>
export async function sendMessage(
    message: string,
    handle?: Handle,
    pending?: PendingSubmission,
): Promise<ChatResponse | ClarificationResponse> {
    const body: ChatRequest =
        handle && pending
            ? {
                  message,
                  supports_clarification: true,
                  conversation_id: handle.conversation_id,
                  submission_id: pending.submission_id,
                  expected_revision: pending.expected_revision,
              }
            : { message, history: [] }
    const data = await request('/api/chat', 'POST', body, handle)
    if (isRecord(data) && 'snapshot' in data) {
        if (!handle || !pending) throw new Error('Unexpected clarification.')
        return parseLifecycle(
            data,
            handle,
            pending.submission_id,
            parseSnapshot,
        )
    }
    const result = parseChatResponse(data)
    if (
        handle &&
        (!result.submission_id ||
            result.conversation_id !== handle.conversation_id ||
            result.submission_id !== pending?.submission_id ||
            (result.revision ?? -1) <= pending.expected_revision ||
            !result.question_at ||
            !result.answer_at)
    )
        throw new Error('The server returned an unexpected response.')
    return result
}

export async function createConversation(): Promise<{
    handle: Handle
    snapshot: Snapshot
}> {
    const body = await request('/api/conversations', 'POST', {})
    if (!isRecord(body))
        throw new Error('The server returned an unexpected response.')
    const snapshot = parseSnapshot(body)
    return {
        handle: {
            conversation_id: snapshot.conversation_id,
            capability: readString(body.capability),
        },
        snapshot,
    }
}

export async function getConversation(handle: Handle): Promise<Snapshot> {
    const snapshot = parseSnapshot(
        await request(
            `/api/conversations/${encodeURIComponent(handle.conversation_id)}`,
            'GET',
            undefined,
            handle,
        ),
    )
    if (snapshot.conversation_id !== handle.conversation_id)
        throw new Error('Unexpected conversation identity.')
    return snapshot
}

export async function deleteConversation(handle: Handle): Promise<void> {
    await request(
        `/api/conversations/${encodeURIComponent(handle.conversation_id)}`,
        'DELETE',
        undefined,
        handle,
    )
}

function readRevision(value: unknown): number {
    if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0)
        throw new Error('The server returned an unexpected response.')
    return value
}

function readTimestamp(value: unknown): string {
    const text = readString(value)
    if (!Number.isFinite(Date.parse(text)))
        throw new Error('The server returned an unexpected response.')
    return text
}

export function parseSnapshot(body: unknown): Snapshot {
    if (
        !isRecord(body) ||
        !Array.isArray(body.turns) ||
        body.turns.length > 10 ||
        typeof body.context_truncated !== 'boolean'
    )
        throw new Error('The server returned an unexpected response.')
    const conversation_id = readString(body.conversation_id)
    const revision = readRevision(body.revision)
    const turns = body.turns.map((turn: unknown) => {
        if (!isRecord(turn) || turn.conversation_id !== conversation_id)
            throw new Error('The server returned an unexpected response.')
        return {
            ...parseChatResponse(turn),
            conversation_id,
            submission_id: readString(turn.submission_id),
            revision: readRevision(turn.revision),
            message: readString(turn.message),
            question_at: readTimestamp(turn.question_at),
            answer_at: readTimestamp(turn.answer_at),
        }
    })
    if (
        turns.some(
            (turn, index) =>
                turn.revision < 1 ||
                turn.revision > revision ||
                (index > 0 && turn.revision <= turns[index - 1].revision),
        )
    )
        throw new Error('The server returned an unexpected response.')
    return {
        conversation_id,
        revision,
        turns,
        expires_at: readTimestamp(body.expires_at),
        context_truncated: body.context_truncated,
        retained_from_revision: readRevision(body.retained_from_revision),
        ...parseSnapshotMetadata(body),
    }
}

function readString(value: unknown): string {
    if (typeof value !== 'string') {
        throw new Error('The server returned an unexpected response.')
    }
    return value
}

function readStringArray(value: unknown): string[] {
    if (!Array.isArray(value)) {
        throw new Error('The server returned an unexpected response.')
    }
    return value.map((item: unknown) => readString(item))
}

type ToolActivity = NonNullable<ChatResponse['tool_calls']>[number]

function readToolActivity(value: unknown): ToolActivity[] {
    if (value === undefined) return []
    if (!Array.isArray(value) || value.length > 8) {
        throw new Error('The server returned an unexpected response.')
    }
    return value.map((item: unknown): ToolActivity => {
        if (
            !isRecord(item) ||
            (item.name !== 'get_database_schema' &&
                item.name !== 'search_games' &&
                item.name !== 'execute_sql' &&
                item.name !== 'display_table' &&
                item.name !== 'unknown_tool') ||
            (item.status !== 'success' && item.status !== 'error')
        ) {
            throw new Error('The server returned an unexpected response.')
        }
        return {
            name: item.name,
            status: item.status,
            summary: readString(item.summary),
            details: item.details === undefined ? '' : readString(item.details),
        }
    })
}

function parseChatResponse(body: unknown): ChatResponse {
    if (!isRecord(body)) {
        throw new Error('The server returned an unexpected response.')
    }
    return {
        ...(body.conversation_id === undefined || body.conversation_id === null
            ? {}
            : {
                  conversation_id: readString(body.conversation_id),
                  submission_id: readString(body.submission_id),
                  revision: readRevision(body.revision),
                  question_at: readTimestamp(body.question_at),
                  answer_at: readTimestamp(body.answer_at),
                  context_truncated: readBoolean(body.context_truncated),
                  retained_from_revision: readRevision(
                      body.retained_from_revision,
                  ),
              }),
        request_id: readString(body.request_id),
        answer: readString(body.answer),
        limitations: readStringArray(body.limitations),
        tool_calls: readToolActivity(body.tool_calls),
        tables: readTables(body.tables),
    }
}

function parseApiError(body: unknown): ApiError | null {
    if (!isRecord(body) || !isRecord(body.error)) return null
    const error = body.error
    if (
        typeof body.request_id !== 'string' ||
        typeof error.code !== 'string' ||
        typeof error.message !== 'string' ||
        typeof error.retryable !== 'boolean'
    )
        return null
    return {
        request_id: body.request_id,
        error: {
            code: error.code,
            message: error.message,
            retryable: error.retryable,
            ...(typeof error.provider_status === 'number' &&
            Number.isInteger(error.provider_status) &&
            error.provider_status >= 400 &&
            error.provider_status <= 599
                ? { provider_status: error.provider_status }
                : {}),
        },
    }
}

function readBoolean(value: unknown): boolean {
    if (typeof value !== 'boolean')
        throw new Error('The server returned an unexpected response.')
    return value
}

// Count compact UTF-8 JSON with ECMAScript number/string serialization.
// The server uses RFC 8785, whose key ordering does not change the byte count.
function readTables(value: unknown): TableAttachment[] {
    if (value === undefined) return []
    const invalid = () =>
        new Error('The server returned an unexpected table attachment.')
    if (
        !Array.isArray(value) ||
        value.length > 8 ||
        new TextEncoder().encode(JSON.stringify(value)).length > 65536
    )
        throw invalid()
    const ids = new Set<string>()
    return value.map((item: unknown): TableAttachment => {
        if (
            !isRecord(item) ||
            typeof item.id !== 'string' ||
            !item.id.length ||
            item.id.length > 100 ||
            ids.has(item.id) ||
            !Array.isArray(item.columns) ||
            item.columns.length < 1 ||
            item.columns.length > 32 ||
            !Array.isArray(item.rows) ||
            item.rows.length > 50 ||
            !isRecord(item.metadata) ||
            typeof item.metadata.query_truncated !== 'boolean' ||
            (item.title !== undefined &&
                item.title !== null &&
                (typeof item.title !== 'string' ||
                    !item.title.length ||
                    item.title.length > 200))
        )
            throw invalid()
        ids.add(item.id)
        const keys = new Set<string>()
        const columns = item.columns.map(
            (column: unknown): TableAttachment['columns'][number] => {
                if (
                    !isRecord(column) ||
                    typeof column.key !== 'string' ||
                    !/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(column.key) ||
                    keys.has(column.key) ||
                    typeof column.label !== 'string' ||
                    !column.label.length ||
                    column.label.length > 200 ||
                    (column.format !== undefined &&
                        column.format !== 'text' &&
                        column.format !== 'number' &&
                        column.format !== 'boolean') ||
                    Object.keys(column).some(
                        (key) => !['key', 'label', 'format'].includes(key),
                    )
                )
                    throw invalid()
                keys.add(column.key)
                return {
                    key: column.key,
                    label: column.label,
                    format: column.format ?? 'text',
                }
            },
        )
        const rows = item.rows.map((row: unknown) => {
            if (
                !isRecord(row) ||
                Object.keys(row).length !== keys.size ||
                Object.keys(row).some((key) => !keys.has(key))
            )
                throw invalid()
            return Object.fromEntries<string | number | boolean | null>(
                columns.map((column) => {
                    const cell = row[column.key]
                    if (
                        cell !== null &&
                        typeof cell !== 'string' &&
                        typeof cell !== 'boolean' &&
                        (typeof cell !== 'number' ||
                            !Number.isFinite(cell) ||
                            (Number.isInteger(cell) &&
                                !Number.isSafeInteger(cell)))
                    )
                        throw invalid()
                    if (
                        cell !== null &&
                        ((column.format === 'number' &&
                            typeof cell !== 'number') ||
                            (column.format === 'boolean' &&
                                typeof cell !== 'boolean'))
                    )
                        throw invalid()
                    return [column.key, cell]
                }),
            )
        })
        return {
            id: item.id,
            title: item.title,
            columns,
            rows,
            metadata: { query_truncated: item.metadata.query_truncated },
        }
    })
}

export async function submitClarification(
    handle: Handle,
    body: AnswerRequest,
): Promise<Snapshot> {
    return parseLifecycle(
        await request(
            `/api/conversations/${encodeURIComponent(handle.conversation_id)}/clarification/answers`,
            'POST',
            body,
            handle,
        ),
        handle,
        body.submission_id,
        parseSnapshot,
    ).snapshot
}

export async function cancelClarification(
    handle: Handle,
    body: CancelRequest,
): Promise<Snapshot> {
    return parseLifecycle(
        await request(
            `/api/conversations/${encodeURIComponent(handle.conversation_id)}/clarification/cancel`,
            'POST',
            body,
            handle,
        ),
        handle,
        body.submission_id,
        parseSnapshot,
    ).snapshot
}
