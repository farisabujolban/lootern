import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import App from '../src/App'

const fetchMock = vi.fn<typeof fetch>()
const answer = {
    request_id: 'request-1',
    answer: '**game** <script>alert(1)</script>',
    limitations: ['Synthetic schema only.'],
}

beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
})

test.each(['', '   '])(
    'rejects an empty or blank question: %j',
    async (message) => {
        const user = userEvent.setup()
        render(<App />)
        const input = screen.getByRole('textbox', { name: 'Your question' })
        await user.clear(input)
        if (message) await user.type(input, message)
        expect(
            screen.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeDisabled()
        // Also exercise the submit guard when submission bypasses the button.
        fireEvent.submit(input.closest('form')!)
        expect(fetchMock).not.toHaveBeenCalled()
    },
)

test('prevents duplicate sends while pending and renders a plain-text answer', async () => {
    let resolve!: (response: Response) => void
    const response = new Promise<Response>((done) => {
        resolve = done
    })
    fetchMock.mockReturnValueOnce(response)
    const user = userEvent.setup()
    render(<App />)
    const input = screen.getByRole('textbox', { name: 'Your question' })
    await user.clear(input)
    await user.type(input, '  Show schema  ')
    await user.dblClick(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(input).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()
    expect(
        screen.getByText('The agent is checking your question.'),
    ).toBeVisible()
    fireEvent.submit(input.closest('form')!)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const signal = fetchMock.mock.calls[0]?.[1]?.signal
    expect(signal).toBeInstanceOf(AbortSignal)
    expect(fetchMock).toHaveBeenCalledWith('/api/chat', {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: 'Show schema', history: [] }),
    })
    await act(async () => {
        resolve(Response.json(answer))
        await response
    })
    const region = await screen.findByRole('region', { name: 'Schema answer' })
    expect(within(region).getByText(answer.answer)).toBeVisible()
    expect(region.querySelector('strong, script')).toBeNull()
    expect(screen.getByRole('note')).toHaveTextContent('Synthetic schema only.')
    expect(input).toBeEnabled()
    expect(
        screen.queryByText('The agent is checking your question.'),
    ).toBeNull()
    // A subsequent turn still sends no conversation history.
    fetchMock.mockResolvedValueOnce(
        Response.json({ ...answer, answer: 'Second answer' }),
    )
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByText('Second answer')).toBeVisible()
    expect(screen.queryByText(answer.answer)).toBeNull()
    expect(fetchMock.mock.calls[1]?.[1]?.body).toBe(
        JSON.stringify({ message: 'Show schema', history: [] }),
    )
})

test.each([
    [503, 'provider_busy', 'AI is temporarily busy.'],
    [
        429,
        'rate_limited',
        'Too many requests. Please wait before trying again.',
    ],
    [
        429,
        'concurrency_limit',
        'The service is busy. Please try again when a run finishes.',
    ],
])(
    'shows %s %s, retains the question, and supports manual retry',
    async (status, code, message) => {
        fetchMock.mockResolvedValueOnce(
            Response.json(
                {
                    request_id: 'failed-1',
                    error: {
                        code,
                        message,
                        retryable: true,
                    },
                },
                { status },
            ),
        )
        const user = userEvent.setup()
        render(<App />)
        await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
        expect(await screen.findByRole('alert')).toHaveTextContent(message)
        expect(screen.getByRole('textbox')).toHaveValue(
            'What tables and columns are available?',
        )
        expect(
            screen.queryByRole('region', { name: 'Schema answer' }),
        ).toBeNull()
        expect(fetchMock).toHaveBeenCalledTimes(1)
        fetchMock.mockResolvedValueOnce(Response.json(answer))
        await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
        expect(
            await screen.findByRole('region', { name: 'Schema answer' }),
        ).toBeVisible()
        expect(screen.queryByRole('alert')).toBeNull()
        expect(fetchMock).toHaveBeenCalledTimes(2)
    },
)

test.each([
    null,
    { answer: 'Missing request ID', limitations: [] },
    { ...answer, answer: 123 },
    { ...answer, limitations: 'wrong type' },
    { ...answer, limitations: [1] },
])('rejects a malformed successful response: %j', async (body) => {
    fetchMock.mockResolvedValueOnce(Response.json(body))
    const user = userEvent.setup()
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
        'The server returned an unexpected response.',
    )
    expect(screen.queryByRole('region', { name: 'Schema answer' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Ask Lootern' })).toBeEnabled()
})

test.each(['network', 'invalid JSON', 'untyped error'])(
    'recovers from %s failures',
    async (kind) => {
        if (kind === 'network')
            fetchMock.mockRejectedValueOnce(new Error('Connection lost.'))
        else if (kind === 'invalid JSON')
            fetchMock.mockResolvedValueOnce(new Response('not JSON'))
        else fetchMock.mockResolvedValueOnce(Response.json({}, { status: 502 }))
        const user = userEvent.setup()
        render(<App />)
        await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
        expect(await screen.findByRole('alert')).toHaveTextContent(
            'You can send your question again.',
        )
        expect(
            screen.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeEnabled()
        expect(
            screen.queryByRole('region', { name: 'Schema answer' }),
        ).toBeNull()
    },
)
