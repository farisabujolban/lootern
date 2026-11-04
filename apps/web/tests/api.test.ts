import { beforeEach, expect, test, vi } from 'vitest'
import { RequestError, sendMessage } from '../src/api'

const fetchMock = vi.fn<typeof fetch>()

const safeError = {
    code: 'provider_request_timeout',
    message: 'The AI provider timed out. Please try again.',
    retryable: true,
}

beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
})

test.each([400, 401, 408, 429, 500, 503, 504, 599])(
    'preserves provider status %i independently of the application HTTP status',
    async (provider_status) => {
        fetchMock.mockResolvedValue(
            Response.json(
                {
                    request_id: 'original',
                    error: { ...safeError, provider_status },
                },
                { status: 504 },
            ),
        )

        const response = sendMessage('Schema')

        await expect(response).rejects.toBeInstanceOf(RequestError)
        await expect(response).rejects.toMatchObject({
            ...safeError,
            provider_status,
        })
    },
)

test.each([undefined, null, '503', true, 503.5, 399, 600, { code: 503 }])(
    'omits absent or invalid optional provider status %j without losing safe error fields',
    async (provider_status) => {
        fetchMock.mockResolvedValue(
            Response.json(
                {
                    request_id: 'original',
                    error: { ...safeError, provider_status },
                },
                { status: 504 },
            ),
        )

        const response = sendMessage('Schema')

        await expect(response).rejects.toBeInstanceOf(RequestError)
        await expect(response).rejects.toMatchObject(safeError)
        await expect(response).rejects.toHaveProperty(
            'provider_status',
            undefined,
        )
    },
)
