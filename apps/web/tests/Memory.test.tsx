import { EditorView } from '@codemirror/view'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import App from '../src/App'

const handle = { conversation_id: 'conversation', capability: 'secret' }
const empty = {
    conversation_id: handle.conversation_id,
    revision: 0,
    expires_at: '2026-10-28T12:00:00Z',
    turns: [],
    context_truncated: false,
    retained_from_revision: 1,
}
const result = {
    request_id: 'original',
    answer: 'Remembered table.',
    limitations: [],
    tool_calls: [
        {
            name: 'display_table',
            status: 'success',
            summary: 'Selected a table for the answer',
            details: '',
        },
    ],
    conversation_id: handle.conversation_id,
    submission_id: 'submission',
    revision: 1,
    question_at: '2026-10-28T10:00:00Z',
    answer_at: '2026-10-28T10:00:01Z',
    context_truncated: false,
    retained_from_revision: 1,
}
const saved = {
    ...empty,
    revision: 1,
    turns: [{ ...result, message: 'Which table?' }],
}
const fetchMock = vi.fn<typeof fetch>()

function chatBody(body: unknown) {
    if (typeof body !== 'string') throw new Error('Missing body')
    return JSON.parse(body) as {
        submission_id: string
        message: string
        expected_revision: number
    }
}

function edit(text: string) {
    const input = screen.getByRole('textbox', { name: 'Your question' })
    const view = EditorView.findFromDOM(input)!
    act(() =>
        view.dispatch({
            changes: { from: 0, to: view.state.doc.length, insert: text },
        }),
    )
}

beforeEach(() => {
    sessionStorage.clear()
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
})

test('restores only the server snapshot after same-tab refresh', async () => {
    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    fetchMock.mockResolvedValue(Response.json(saved))
    render(<App />)
    expect(await screen.findByText('Remembered table.')).toBeVisible()
    expect(screen.getByText('Which table?')).toBeVisible()
    expect(
        screen.getByRole('button', { name: 'Display table · Completed' }),
    ).toBeVisible()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0]?.[1]?.headers).toEqual({
        'Content-Type': 'application/json',
        Authorization: 'Bearer secret',
    })
    expect(sessionStorage.getItem('lootern-conversation')).not.toContain(
        'Which table?',
    )
})

test('a lost response reconciles one completed bubble without resubmitting', async () => {
    let committed: typeof saved | undefined
    const submissions: string[] = []
    fetchMock.mockImplementation(async (path, options) => {
        if (path === '/api/conversations')
            return await Promise.resolve(
                Response.json({ ...empty, capability: handle.capability }),
            )
        if (path === '/api/chat') {
            if (typeof options?.body !== 'string')
                throw new Error('Missing body')
            const body: unknown = JSON.parse(options.body)
            if (
                typeof body !== 'object' ||
                body === null ||
                !('submission_id' in body)
            )
                throw new Error('Missing identity')
            submissions.push(String(body.submission_id))
            const turn = {
                ...result,
                submission_id: String(body.submission_id),
                message: 'Which table?',
            }
            committed = { ...saved, turns: [turn] }
            if (submissions.length === 1) throw new TypeError('Lost response')
            return Response.json(turn)
        }
        return Response.json(committed)
    })
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('button', { name: 'Reset chat' })
    edit('Which table?')
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    await screen.findByText('Remembered table.')
    expect(submissions).toHaveLength(1)
    expect(screen.getAllByText('Which table?')).toHaveLength(1)
    expect(screen.getAllByRole('article', { name: 'Answer' })).toHaveLength(1)
})

test('a successful POST survives a rate-limited snapshot refresh without resubmission', async () => {
    let finishRefresh!: (response: Response) => void
    const refresh = new Promise<Response>((resolve) => {
        finishRefresh = resolve
    })
    fetchMock.mockResolvedValueOnce(
        Response.json({ ...empty, capability: handle.capability }),
    )
    fetchMock.mockImplementationOnce(async (_path, options) => {
        const body = chatBody(options?.body)
        return await Promise.resolve(
            Response.json({ ...result, submission_id: body.submission_id }),
        )
    })
    fetchMock.mockReturnValueOnce(refresh)
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('button', { name: 'Reset chat' })
    edit('Which table?')
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3))
    expect(fetchMock.mock.calls[2]?.[1]?.method).toBe('GET')
    expect(screen.getByText('Remembered table.')).toBeVisible()
    await act(async () => {
        finishRefresh(
            Response.json(
                {
                    request_id: 'refresh',
                    error: {
                        code: 'rate_limited',
                        message: 'Too many requests.',
                        retryable: true,
                    },
                },
                { status: 429 },
            ),
        )
        await refresh
    })
    await waitFor(() => expect(screen.getByRole('alert')).toBeVisible())
    expect(screen.getByText('Remembered table.')).toBeVisible()
    expect(screen.getByRole('alert')).toHaveTextContent(/refresh/i)
    expect(screen.getAllByText('Which table?')).toHaveLength(1)
    expect(screen.getAllByRole('article', { name: 'Answer' })).toHaveLength(1)
    expect(
        EditorView.findFromDOM(
            screen.getByRole('textbox', { name: 'Your question' }),
        )!.state.doc.toString(),
    ).toBe('')
    expect(screen.getByRole('button', { name: 'Ask Lootern' })).toBeDisabled()
    expect(sessionStorage.getItem('lootern-conversation')).toContain('secret')

    fetchMock.mockImplementationOnce(async (_path, options) => {
        const body = chatBody(options?.body)
        return await Promise.resolve(
            Response.json({
                ...result,
                submission_id: body.submission_id,
                revision: 2,
                answer: 'The same table.',
            }),
        )
    })
    fetchMock.mockRejectedValueOnce(new TypeError('Refresh unavailable'))
    edit('And its columns?')
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    await screen.findByText('The same table.')
    const firstBody = chatBody(fetchMock.mock.calls[1]?.[1]?.body)
    const nextBody = chatBody(fetchMock.mock.calls[3]?.[1]?.body)
    expect(nextBody).toMatchObject({
        message: 'And its columns?',
        expected_revision: 1,
    })
    expect(nextBody.submission_id).not.toBe(firstBody.submission_id)
    expect(screen.getAllByRole('article', { name: 'Answer' })).toHaveLength(2)
})

test.each(['conversation_capacity', 'configuration_unavailable'])(
    'never falls back to independent mode on %s',
    async (code) => {
        fetchMock.mockResolvedValue(
            Response.json(
                {
                    request_id: 'r',
                    error: { code, message: 'Try later.', retryable: true },
                },
                { status: 503 },
            ),
        )
        render(<App />)
        await screen.findByRole('button', { name: 'Retry connection' })
        expect(
            screen.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeDisabled()
        expect(fetchMock).toHaveBeenCalledTimes(1)
    },
)

test('restart loss requires choosing a new conversation without uploading an old transcript', async () => {
    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    fetchMock.mockResolvedValueOnce(
        Response.json(
            {
                request_id: 'r',
                error: {
                    code: 'conversation_unavailable',
                    message: 'Gone.',
                    retryable: false,
                },
            },
            { status: 404 },
        ),
    )
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    fetchMock.mockResolvedValue(
        Response.json({ ...empty, capability: handle.capability }),
    )
    render(<App />)
    const user = userEvent.setup()
    await user.click(
        await screen.findByRole('button', { name: 'Start a new chat' }),
    )
    await screen.findByRole('button', { name: 'Reset chat' })
    expect(fetchMock.mock.calls[1]?.[1]?.method).toBe('DELETE')
    expect(fetchMock.mock.calls[2]?.[0]).toBe('/api/conversations')
    expect(fetchMock.mock.calls[2]?.[1]?.body).toBe('{}')
})

test('a busy reset preserves the transcript and capability', async () => {
    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    fetchMock.mockResolvedValueOnce(Response.json(saved))
    fetchMock.mockResolvedValue(
        Response.json(
            {
                request_id: 'r',
                error: {
                    code: 'conversation_busy',
                    message: 'Busy.',
                    retryable: true,
                },
            },
            { status: 409 },
        ),
    )
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText('Remembered table.')
    await user.click(screen.getByRole('button', { name: 'Reset chat' }))
    await waitFor(() =>
        expect(screen.getByRole('alert')).toHaveTextContent('Busy.'),
    )
    expect(screen.getByText('Remembered table.')).toBeVisible()
    expect(sessionStorage.getItem('lootern-conversation')).toContain('secret')
})

test('refresh accepts lifecycle revision gaps between completed turns', async () => {
    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    fetchMock.mockResolvedValue(
        Response.json({
            ...saved,
            revision: 5,
            turns: [
                ...saved.turns,
                {
                    ...result,
                    submission_id: 'resumed-submission',
                    revision: 4,
                    message: 'Compare those tables.',
                    answer: 'The completed comparison.',
                },
            ],
        }),
    )
    render(<App />)
    expect(await screen.findByText('The completed comparison.')).toBeVisible()
    expect(screen.getByText('Remembered table.')).toBeVisible()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('a rejected new question keeps its draft when reconciliation returns the previous completed attempt', async () => {
    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    const previous = {
        ...saved,
        attempt: {
            attempt_id: 'attempt',
            submission_id: 'submission',
            request_id: 'original',
            status: 'completed',
            message: 'Which table?',
            clarification: null,
        },
    }
    fetchMock.mockImplementation((_path, options) =>
        Promise.resolve(
            options?.method === 'POST'
                ? Response.json(
                      {
                          request_id: 'rate',
                          error: {
                              code: 'rate_limited',
                              message: 'Try later.',
                              retryable: true,
                          },
                      },
                      { status: 429 },
                  )
                : Response.json(previous),
        ),
    )
    render(<App />)
    await screen.findByText('Remembered table.')
    edit('And its columns?')
    await userEvent.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Try later.')
    expect(
        EditorView.findFromDOM(
            screen.getByRole('textbox', { name: 'Your question' }),
        )!.state.doc.toString(),
    ).toBe('And its columns?')
    expect(screen.getByText('Remembered table.')).toBeVisible()
})
