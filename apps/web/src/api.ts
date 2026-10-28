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

export async function sendMessage(message: string): Promise<ChatResponse> {
    const request: ChatRequest = { message, history: [] }
    const response = await fetch('/api/chat', {
        method: 'POST',
        signal: AbortSignal.timeout(70_000),
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
    })
    const body: unknown = await response.json()
    if (!response.ok) {
        const error = parseApiError(body)
        throw new Error(
            error?.error.message ??
                'The server could not complete the request.',
        )
    }
    return parseChatResponse(body)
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
