export type ChatRequest = { message: string; history: [] }
export type ChatResponse = {
    request_id: string
    answer: string
    limitations: string[]
}
export type ApiError = {
    request_id: string
    error: { code: string; message: string; retryable: boolean }
}

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null
}

export async function sendMessage(message: string): Promise<ChatResponse> {
    const request: ChatRequest = { message, history: [] }
    const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
    })
    const body: unknown = await response.json()
    if (!response.ok) {
        const error = isRecord(body) ? body.error : undefined
        throw new Error(
            isRecord(error) && typeof error.message === 'string'
                ? error.message
                : 'The server could not complete the request.',
        )
    }
    if (
        !isRecord(body) ||
        typeof body.request_id !== 'string' ||
        typeof body.answer !== 'string' ||
        !Array.isArray(body.limitations) ||
        body.limitations.some((item: unknown) => typeof item !== 'string')
    ) {
        throw new Error('The server returned an unexpected response.')
    }
    return body as ChatResponse
}
