import type { operations } from './generated/api'

type ChatRequest =
    operations['chat']['requestBody']['content']['application/json']
export type ChatResponse =
    operations['chat']['responses'][200]['content']['application/json']
type ApiError =
    operations['chat']['responses'][429]['content']['application/json']

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null
}

export class RequestError extends Error {
    code: string
    retryable: boolean
    constructor(message: string, code: string, retryable: boolean) {
        super(message)
        this.code = code
        this.retryable = retryable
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
        )
    }
    return data
}

export async function sendMessage(
    message: string,
    handle?: Handle,
    pending?: PendingSubmission,
): Promise<ChatResponse> {
    const body: ChatRequest =
        handle && pending
            ? {
                  message,
                  conversation_id: handle.conversation_id,
                  submission_id: pending.submission_id,
                  expected_revision: pending.expected_revision,
              }
            : { message, history: [] }
    const result = parseChatResponse(
        await request('/api/chat', 'POST', body, handle),
    )
    if (
        handle &&
        (!result.submission_id ||
            result.conversation_id !== handle.conversation_id ||
            result.submission_id !== pending?.submission_id ||
            result.revision !== pending.expected_revision + 1 ||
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
    return parseSnapshot(
        await request(
            `/api/conversations/${encodeURIComponent(handle.conversation_id)}`,
            'GET',
            undefined,
            handle,
        ),
    )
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

function parseSnapshot(body: unknown): Snapshot {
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
                turn.revision !== revision - turns.length + index + 1,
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
        },
    }
}

function readBoolean(value: unknown): boolean {
    if (typeof value !== 'boolean')
        throw new Error('The server returned an unexpected response.')
    return value
}
