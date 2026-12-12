import { EditorView } from '@codemirror/view'
import {
    act,
    fireEvent,
    render,
    screen,
    within,
    waitFor,
} from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import App from '../src/App'

function edit(input: HTMLElement, text: string) {
    const view = EditorView.findFromDOM(input)!
    act(() =>
        view.dispatch({
            changes: { from: 0, to: view.state.doc.length, insert: text },
        }),
    )
}

const fetchMock = vi.fn<typeof fetch>()

const answer = {
    request_id: 'request-1',
    answer: 'The game table is available.',
    limitations: ['Synthetic schema only.'],
}

beforeEach(() => {
    fetchMock.mockReset()
    sessionStorage.clear()
    vi.stubGlobal('fetch', (path: string, options?: RequestInit) => {
        if (path === '/api/voice' && (options?.method ?? 'GET') === 'GET')
            return Promise.resolve(Response.json({ enabled: false }))

        return path === '/api/conversations'
            ? Promise.resolve(
                  Response.json(
                      {
                          request_id: 'disabled',
                          error: {
                              code: 'conversation_memory_disabled',
                              message: 'Disabled',
                              retryable: false,
                          },
                      },
                      { status: 503 },
                  ),
              )
            : fetchMock(path, options)
    })
})

test.each(['', '   '])(
    'rejects an empty or blank question: %j',
    async (message) => {
        await renderApp()
        const input = screen.getByRole('textbox', { name: 'Your question' })
        edit(input, message)
        expect(
            screen.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeDisabled()
        // Also exercise the submit guard when submission bypasses the button.
        fireEvent.submit(input.closest('form')!)
        expect(fetchMock).not.toHaveBeenCalled()
    },
)

test('prevents duplicate sends while pending and renders an answer', async () => {
    let resolve!: (response: Response) => void

    const response = new Promise<Response>((done) => {
        resolve = done
    })

    fetchMock.mockReturnValueOnce(response)
    const user = userEvent.setup()
    await renderApp()
    const input = screen.getByRole('textbox', { name: 'Your question' })
    edit(input, '  Show schema  ')
    await user.dblClick(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(input).toHaveAttribute('aria-disabled', 'true')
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
    const region = await screen.findByRole('article', { name: 'Answer' })
    expect(within(region).getByText(answer.answer)).toBeVisible()
    expect(region.querySelector('strong, script')).toBeNull()
    expect(screen.getByRole('note')).toHaveTextContent('Synthetic schema only.')
    expect(input).toHaveAttribute('aria-disabled', 'false')
    expect(
        screen.queryByText('The agent is checking your question.'),
    ).toBeNull()
    // A subsequent turn still sends no conversation history.
    fetchMock.mockResolvedValueOnce(
        Response.json({ ...answer, answer: 'Second answer' }),
    )
    expect(EditorView.findFromDOM(input)!.state.doc.toString()).toBe('')
    edit(input, 'Show games')
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByText('Second answer')).toBeVisible()
    expect(screen.getByText(answer.answer)).toBeVisible()
    expect(screen.getByText('Show schema')).toBeVisible()
    expect(screen.getByText('Show games')).toBeVisible()
    expect(fetchMock.mock.calls[1]?.[1]?.body).toBe(
        JSON.stringify({ message: 'Show games', history: [] }),
    )
})

test.each([
    [503, 'provider_busy', 'AI is temporarily busy.'],
    [
        503,
        'model_temporarily_unavailable',
        'AI chat is temporarily unavailable. Please try again shortly.',
    ],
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
        await renderApp()
        edit(
            screen.getByRole('textbox'),
            'What tables and columns are available?',
        )
        await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
        expect(await screen.findByRole('alert')).toHaveTextContent(message)
        expect(screen.getByRole('textbox')).toHaveTextContent(
            'What tables and columns are available?',
        )
        expect(screen.queryByRole('article', { name: 'Answer' })).toBeNull()
        expect(fetchMock).toHaveBeenCalledTimes(1)
        fetchMock.mockResolvedValueOnce(Response.json(answer))
        await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
        expect(
            await screen.findByRole('article', { name: 'Answer' }),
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
    await renderApp()
    edit(screen.getByRole('textbox'), 'What tables and columns are available?')
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
        'The server returned an unexpected response.',
    )
    expect(screen.queryByRole('article', { name: 'Answer' })).toBeNull()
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
        await renderApp()
        edit(
            screen.getByRole('textbox'),
            'What tables and columns are available?',
        )
        await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
        expect(await screen.findByRole('alert')).toHaveTextContent(
            'You can send your question again.',
        )
        expect(
            screen.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeEnabled()
        expect(screen.queryByRole('article', { name: 'Answer' })).toBeNull()
    },
)

test('a failed later question preserves completed turns and the draft for retry', async () => {
    fetchMock.mockResolvedValueOnce(Response.json(answer))
    const user = userEvent.setup()
    await renderApp()
    edit(screen.getByRole('textbox'), 'What tables and columns are available?')
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByText(answer.answer)).toBeVisible()
    const input = screen.getByRole('textbox', { name: 'Your question' })
    edit(input, 'Find Half-Life')
    fetchMock.mockRejectedValueOnce(new Error('Connection lost.'))
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
        'Connection lost.',
    )
    expect(screen.getByText(answer.answer)).toBeVisible()
    expect(input).toHaveTextContent('Find Half-Life')
    fetchMock.mockResolvedValueOnce(
        Response.json({ ...answer, answer: 'Found Half-Life.' }),
    )
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByText('Found Half-Life.')).toBeVisible()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getAllByText('Find Half-Life')).toHaveLength(1)
    expect(EditorView.findFromDOM(input)!.state.doc.toString()).toBe('')
    expect(fetchMock.mock.calls[2]?.[1]?.body).toBe(
        JSON.stringify({ message: 'Find Half-Life', history: [] }),
    )
})

test('deduplicates general data caveats and keeps response warnings on the answer', async () => {
    const caveat =
        'Results describe only loaded catalog data; empty results do not establish absence from Steam.'

    const warning =
        'The row limit omitted results; this subset cannot establish a global total.'

    fetchMock.mockImplementation(() =>
        Promise.resolve(
            Response.json({
                ...answer,
                limitations: [caveat, warning],
            }),
        ),
    )
    const user = userEvent.setup()
    await renderApp()
    edit(screen.getByRole('textbox'), 'What tables and columns are available?')
    expect(screen.queryByText('About this data')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    await screen.findByRole('article', { name: 'Answer' })
    expect(screen.getByRole('note')).toHaveTextContent(warning)
    expect(screen.getByText(caveat)).not.toBeVisible()
    await user.click(screen.getByText('About this data'))
    expect(screen.getByText(caveat)).toBeVisible()
    edit(
        screen.getByRole('textbox', { name: 'Your question' }),
        'Next question',
    )
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    await waitFor(() =>
        expect(screen.getAllByRole('article', { name: 'Answer' })).toHaveLength(
            2,
        ),
    )
    expect(screen.getAllByText(caveat)).toHaveLength(1)
    expect(screen.getAllByRole('note')).toHaveLength(2)
})

test('starts empty and sends the suggestion once without restoring it after failure or success', async () => {
    let resolve!: (response: Response) => void

    const response = new Promise<Response>((done) => {
        resolve = done
    })

    fetchMock.mockReturnValueOnce(response)
    const user = userEvent.setup()
    await renderApp()
    const input = screen.getByRole('textbox', { name: 'Your question' })

    const suggestion = screen.getByRole('button', {
        name: 'What tables and columns are available?',
    })

    expect(EditorView.findFromDOM(input)!.state.doc.toString()).toBe('')
    expect(screen.getByRole('button', { name: 'Ask Lootern' })).toBeDisabled()
    expect(fetchMock).not.toHaveBeenCalled()
    await user.dblClick(suggestion)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0]?.[1]?.body).toBe(
        JSON.stringify({
            message: 'What tables and columns are available?',
            history: [],
        }),
    )
    expect(
        screen.queryByRole('group', { name: 'Suggested questions' }),
    ).toBeNull()
    await act(async () => {
        resolve(Response.json({}, { status: 502 }))
        await response
    })
    expect(await screen.findByRole('alert')).toBeVisible()
    expect(EditorView.findFromDOM(input)!.state.doc.toString()).toBe(
        'What tables and columns are available?',
    )
    expect(
        screen.queryByRole('group', { name: 'Suggested questions' }),
    ).toBeNull()
    fetchMock.mockResolvedValueOnce(Response.json(answer))
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByRole('article', { name: 'Answer' })).toBeVisible()
    expect(EditorView.findFromDOM(input)!.state.doc.toString()).toBe('')
    expect(
        screen.queryByRole('group', { name: 'Suggested questions' }),
    ).toBeNull()
})

test('shows completed and failed tool calls with collapsible plain-text details', async () => {
    fetchMock.mockResolvedValueOnce(
        Response.json({
            ...answer,
            tool_calls: [
                {
                    name: 'get_database_schema',
                    status: 'success',
                    summary: 'Inspected 15 tables',
                    details: 'game\ncategory',
                },
                {
                    name: 'execute_sql',
                    status: 'error',
                    summary: 'Tool did not complete successfully',
                    details: '<script>alert(1)</script>',
                },
                {
                    name: 'display_table',
                    status: 'success',
                    summary: 'Selected a table for the answer',
                    details: '',
                },
            ],
        }),
    )
    const user = userEvent.setup()
    await renderApp()
    await user.click(
        screen.getByRole('button', {
            name: 'What tables and columns are available?',
        }),
    )
    const tools = await screen.findByRole('group', { name: 'Tools used' })

    const schema = within(tools).getByRole('button', {
        name: 'Inspect database schema · Completed',
    })

    expect(schema).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('Inspected 15 tables')).toBeNull()
    await user.click(schema)
    expect(screen.getByText('Inspected 15 tables')).toBeVisible()
    expect(screen.getByText('game category')).toBeVisible()

    const failure = within(tools).getByRole('button', {
        name: 'Execute SQL · Failed',
    })

    await user.click(failure)
    expect(screen.getByText('<script>alert(1)</script>')).toBeVisible()
    expect(tools.querySelector('script')).toBeNull()
    await user.click(
        within(tools).getByRole('button', {
            name: 'Display table · Completed',
        }),
    )
    expect(screen.getByText('Selected a table for the answer')).toBeVisible()
})

test('rejects malformed tool activity instead of showing invented execution states', async () => {
    fetchMock.mockResolvedValueOnce(
        Response.json({
            ...answer,
            tool_calls: [
                { name: 'execute_sql', status: 'running', summary: 'Running' },
            ],
        }),
    )
    const user = userEvent.setup()
    await renderApp()
    await user.click(
        screen.getByRole('button', {
            name: 'What tables and columns are available?',
        }),
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(
        'The server returned an unexpected response.',
    )
    expect(screen.queryByRole('group', { name: 'Tools used' })).toBeNull()
})

async function renderApp() {
    render(<App />)
    await screen.findByText('Each question is independent.')
    await waitFor(() =>
        expect(screen.queryByRole('button', { name: 'Working…' })).toBeNull(),
    )
}
