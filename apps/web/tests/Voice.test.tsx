import { EditorView } from '@codemirror/view'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Room, RoomEvent } from 'livekit-client'
import type { RemoteParticipant } from 'livekit-client'
import { expect, test, vi } from 'vitest'
import { z } from 'zod'
import App from '../src/App'
import type { Snapshot } from '../src/api'
import { completed, handle } from './clarification-fixtures'

function workerEvent(room: Room, event: Record<string, string>) {
    room.emit(
        RoomEvent.DataReceived,
        new TextEncoder().encode(JSON.stringify(event)),
        // SAFETY: The data handler reads only the participant identity.
        { identity: 'worker' } as RemoteParticipant,
        undefined,
        'lootern.voice',
    )
}

test('stopping voice waits for revocation and reconciliation while preserving the draft', async () => {
    const room = new Room()
    vi.spyOn(room, 'connect').mockResolvedValue(undefined)
    vi.spyOn(room, 'startAudio').mockResolvedValue(undefined)

    const disconnect = vi.spyOn(room, 'disconnect').mockResolvedValue(undefined)

    const setMicrophoneEnabled = vi
        .spyOn(room.localParticipant, 'setMicrophoneEnabled')
        .mockResolvedValue(undefined)

    vi.spyOn(room.localParticipant, 'publishData').mockResolvedValue(undefined)

    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    const conversation = `/api/conversations/${handle.conversation_id}`
    let resolveRelease!: (response: Response) => void
    let resolveRefresh!: (response: Response) => void

    const release = new Promise<Response>((resolve) => {
        resolveRelease = resolve
    })

    const refresh = new Promise<Response>((resolve) => {
        resolveRefresh = resolve
    })

    const revokeRoom = vi
        .fn<() => Promise<Response>>()
        .mockReturnValueOnce(release)
        .mockResolvedValueOnce(new Response(null, { status: 204 }))

    let snapshot = completed()

    const snapshots = vi
        .fn<() => Promise<Response>>()
        .mockResolvedValueOnce(Response.json(snapshot))
        .mockReturnValueOnce(refresh)

    const fetchMock = vi.fn<typeof fetch>().mockImplementation((path) => {
        switch (path) {
            case '/api/voice':
                return Promise.resolve(Response.json({ enabled: true }))
            case conversation:
                return snapshots()
            case `${conversation}/voice`:
                return Promise.resolve(
                    Response.json({
                        url: 'wss://voice.test',
                        token: 'token',
                        room: 'room',
                        worker: 'worker',
                    }),
                )
            case `${conversation}/voice/room`:
                return revokeRoom()
            default:
                return Promise.reject(new Error('Unexpected fetch request'))
        }
    })

    vi.stubGlobal('fetch', fetchMock)

    const user = userEvent.setup()
    render(<App createVoiceRoom={() => room} />)
    const start = await screen.findByRole('button', { name: 'Start voice' })
    const input = screen.getByRole('textbox', { name: 'Your question' })
    const editor = EditorView.findFromDOM(input)!

    function edit(text: string) {
        act(() =>
            editor.dispatch({
                changes: {
                    from: 0,
                    to: editor.state.doc.length,
                    insert: text,
                },
            }),
        )
    }

    expect(start).toBeEnabled()
    act(() => {
        editor.dispatch({ changes: { from: 0, insert: 'a' } })
        // The document changed, but React has not committed the button state.
        expect(start).toBeEnabled()
        start.click()
    })
    expect(screen.queryByRole('button', { name: 'Stop voice' })).toBeNull()

    for (const draft of ['Unsent question', '   ']) {
        edit(draft)
        expect(screen.queryByRole('button', { name: 'Start voice' })).toBeNull()
        const send = screen.getByRole('button', { name: 'Ask Lootern' })
        expect(send).toBe(start)
        expect(send).toHaveAttribute('type', 'submit')

        if (draft.trim()) expect(send).toBeEnabled()
        else expect(send).toBeDisabled()

        expect(
            screen.getByRole('button', { name: 'Dictate into composer' }),
        ).toBeEnabled()
    }

    expect(fetchMock.mock.calls.map(([path]) => path)).not.toContain(
        `${conversation}/voice`,
    )

    edit('')
    expect(screen.getByRole('button', { name: 'Start voice' })).toBe(start)
    expect(start).toHaveAttribute('type', 'button')
    expect(start).toBeEnabled()
    await user.click(start)
    await waitFor(() =>
        expect(setMicrophoneEnabled.mock.calls[0]?.[0]).toBe(true),
    )

    edit('Draft while voice is active')

    const [turn] = snapshot.turns

    const voiceTurn = {
        ...turn,
        submission_id: 'voice-turn',
        message: 'Recommend a game',
        answer: 'Voice reply.',
        revision: snapshot.revision + 1,
    }

    act(() =>
        workerEvent(room, {
            kind: 'transcript',
            submission_id: voiceTurn.submission_id,
            text: voiceTurn.message,
        }),
    )
    expect(screen.getByRole('button', { name: 'Stop voice' })).toBeEnabled()

    const stop = screen.getByRole('button', { name: 'Stop voice' })
    expect(stop).toBeEnabled()
    await user.click(stop)

    expect(disconnect).toHaveBeenCalledOnce()
    expect(revokeRoom).toHaveBeenCalledOnce()
    expect(snapshots).toHaveBeenCalledTimes(1)
    expect(input).toHaveAttribute('contenteditable', 'false')

    // The voice turn commits while the room DELETE is still pending.
    snapshot = {
        ...snapshot,
        revision: voiceTurn.revision,
        attempt: {
            ...snapshot.attempt!,
            submission_id: voiceTurn.submission_id,
            message: voiceTurn.message,
        },
        turns: [turn, voiceTurn],
    }

    await act(async () => {
        resolveRelease(new Response(null, { status: 503 }))
        await release
    })
    expect(snapshots).toHaveBeenCalledTimes(1)
    expect(input).toHaveAttribute('contenteditable', 'false')
    await user.click(
        screen.getByRole('button', { name: 'Retry stopping voice' }),
    )
    expect(revokeRoom).toHaveBeenCalledTimes(2)

    expect(snapshots).toHaveBeenCalledTimes(2)
    expect(input).toHaveAttribute('contenteditable', 'false')
    await act(async () => {
        resolveRefresh(Response.json(snapshot))
        await refresh
    })
    expect(await screen.findByText(voiceTurn.answer)).toBeVisible()
    await waitFor(() =>
        expect(input).toHaveAttribute('contenteditable', 'true'),
    )
    expect(screen.getByRole('button', { name: 'Ask Lootern' })).toBeEnabled()
    expect(disconnect).toHaveBeenCalledOnce()
    expect(screen.queryByRole('button', { name: 'Start voice' })).toBeNull()
    expect(editor.state.doc.toString()).toBe('Draft while voice is active')
    expect(sessionStorage.getItem('lootern-conversation')).toBe(
        JSON.stringify(handle),
    )
    expect(screen.getByText(turn.message)).toBeVisible()
    expect(screen.getByText(turn.answer)).toBeVisible()
})

test.each(['idle', 'submitting', 'refreshing'])(
    'recovers an expired conversation when stopping %s voice',
    async (status) => {
        const room = new Room()
        vi.spyOn(room, 'connect').mockResolvedValue(undefined)
        vi.spyOn(room, 'startAudio').mockResolvedValue(undefined)

        const disconnect = vi
            .spyOn(room, 'disconnect')
            .mockResolvedValue(undefined)

        vi.spyOn(
            room.localParticipant,
            'setMicrophoneEnabled',
        ).mockResolvedValue(undefined)
        vi.spyOn(room.localParticipant, 'publishData').mockResolvedValue(
            undefined,
        )

        sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
        const conversation = `/api/conversations/${handle.conversation_id}`
        const snapshot = completed()

        const replacement = {
            ...snapshot,
            conversation_id: 'replacement-chat',
            capability: 'replacement-capability',
            revision: 0,
            turns: [],
            attempt: null,
        }

        const unavailable = () =>
            Response.json(
                {
                    request_id: 'r',
                    error: {
                        code: 'conversation_unavailable',
                        message: 'This conversation is no longer available.',
                        retryable: false,
                    },
                },
                { status: 404 },
            )

        let resolveRefresh!: (response: Response) => void

        const refresh = new Promise<Response>((resolve) => {
            resolveRefresh = resolve
        })

        const snapshots = vi
            .fn<() => Promise<Response>>()
            .mockResolvedValueOnce(Response.json(snapshot))
            .mockReturnValueOnce(refresh)

        const revokeRoom = vi.fn(unavailable)

        const fetchMock = vi
            .fn<typeof fetch>()
            .mockImplementation(async (path, init) => {
                switch (path) {
                    case '/api/voice':
                        return Response.json({ enabled: true })
                    case conversation:
                        return init?.method === 'DELETE'
                            ? unavailable()
                            : snapshots()
                    case `${conversation}/voice`:
                        return Response.json({
                            url: 'wss://voice.test',
                            token: 'token',
                            room: 'room',
                            worker: 'worker',
                        })
                    case `${conversation}/voice/room`:
                        return revokeRoom()
                    case '/api/conversations':
                        return Response.json(replacement, { status: 201 })
                    default:
                        throw new Error('Unexpected fetch request')
                }
            })

        vi.stubGlobal('fetch', fetchMock)

        const user = userEvent.setup()
        render(<App createVoiceRoom={() => room} showResetChatButton />)
        await user.click(
            await screen.findByRole('button', { name: 'Start voice' }),
        )
        await waitFor(() =>
            expect(room.listenerCount(RoomEvent.DataReceived)).toBe(1),
        )

        const input = screen.getByRole('textbox', { name: 'Your question' })
        const editor = EditorView.findFromDOM(input)!
        const draft = 'Draft while voice is active'
        act(() => {
            editor.dispatch({ changes: { from: 0, insert: draft } })

            if (status !== 'idle')
                workerEvent(room, {
                    kind: 'transcript',
                    submission_id: 'voice-turn',
                    text: 'Voice question',
                })

            if (status === 'refreshing')
                workerEvent(room, {
                    kind: 'settled',
                    submission_id: 'voice-turn',
                })
        })

        await user.click(screen.getByRole('button', { name: 'Stop voice' }))
        await user.click(
            await screen.findByRole('button', { name: 'Start a new chat' }),
        )
        expect(
            await screen.findByRole('button', { name: 'Reset chat' }),
        ).toBeEnabled()
        expect(revokeRoom).toHaveBeenCalledOnce()
        expect(disconnect).toHaveBeenCalledOnce()
        expect(snapshots).toHaveBeenCalledTimes(status === 'refreshing' ? 2 : 1)
        expect(fetchMock).toHaveBeenCalledWith(
            '/api/conversations',
            expect.objectContaining({ method: 'POST', body: '{}' }),
        )

        if (status === 'refreshing') {
            await act(async () => {
                resolveRefresh(Response.json(snapshot))
                await refresh
            })
        }

        expect(screen.queryByText(snapshot.turns[0].answer)).toBeNull()
        expect(screen.queryByText('Voice question')).toBeNull()
        expect(
            screen.queryByRole('button', { name: 'Retry stopping voice' }),
        ).toBeNull()
        expect(input).toHaveAttribute('contenteditable', 'true')
        expect(editor.state.doc.toString()).toBe(draft)
        expect(
            screen.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeEnabled()
    },
)

test('a transcript acknowledgment timeout reopens the composer while voice keeps listening', async () => {
    const room = new Room()
    vi.spyOn(room, 'connect').mockResolvedValue(undefined)
    vi.spyOn(room, 'startAudio').mockResolvedValue(undefined)
    vi.spyOn(room, 'disconnect').mockResolvedValue(undefined)
    vi.spyOn(room.localParticipant, 'setMicrophoneEnabled').mockResolvedValue(
        undefined,
    )

    const publishData = vi
        .spyOn(room.localParticipant, 'publishData')
        .mockResolvedValue(undefined)

    sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
    const conversation = `/api/conversations/${handle.conversation_id}`

    let snapshot: Snapshot = {
        conversation_id: handle.conversation_id,
        revision: 0,
        expires_at: '2099-10-30T12:00:00Z',
        turns: [],
        context_truncated: false,
        retained_from_revision: 1,
    }

    const fetchMock = vi.fn<typeof fetch>().mockImplementation((path, init) => {
        switch (path) {
            case '/api/voice':
                return Promise.resolve(Response.json({ enabled: true }))
            case conversation:
                return Promise.resolve(Response.json(snapshot))
            case `${conversation}/voice`:
                return Promise.resolve(
                    Response.json({
                        url: 'wss://voice.test',
                        token: 'token',
                        room: 'room',
                        worker: 'worker',
                    }),
                )
            case `${conversation}/voice/room`:
                return release
            case '/api/chat': {
                const body = z
                    .object({
                        submission_id: z.string(),
                        message: z.string(),
                    })
                    .parse(JSON.parse(z.string().parse(init?.body)))

                const turn = {
                    ...completed().turns[0],
                    ...body,
                    revision: 1,
                    answer: 'Typed follow-up answered.',
                }

                snapshot = { ...snapshot, revision: 1, turns: [turn] }

                return Promise.resolve(Response.json(turn))
            }

            default:
                return Promise.reject(new Error('Unexpected fetch request'))
        }
    })

    vi.stubGlobal('fetch', fetchMock)

    let resolveRelease!: (response: Response) => void

    const release = new Promise<Response>((resolve) => {
        resolveRelease = resolve
    })

    const user = userEvent.setup()
    render(<App createVoiceRoom={() => room} />)
    await user.click(await screen.findByRole('button', { name: 'Start voice' }))
    await waitFor(() =>
        expect(room.listenerCount(RoomEvent.DataReceived)).toBe(1),
    )
    act(() => {
        workerEvent(room, { kind: 'listening' })
        workerEvent(room, { kind: 'transcribing' })
        workerEvent(room, {
            kind: 'transcript',
            submission_id: 'voice-turn',
            text: 'Compare games',
        })
    })

    expect(screen.getByText('Compare games')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Stop voice' })).toBeEnabled()
    expect(publishData).toHaveBeenCalledOnce()

    act(() => {
        workerEvent(room, {
            kind: 'settled',
            submission_id: 'voice-turn',
            message:
                'The voice question timed out before it could be sent. Try again or type your question.',
        })
        workerEvent(room, { kind: 'listening' })
    })

    expect(
        await screen.findByText(/timed out before it could be sent/),
    ).toBeVisible()
    expect(screen.getByText('Listening')).toBeVisible()
    expect(screen.queryByText('Compare games')).not.toBeInTheDocument()
    expect(
        screen.getByRole('button', { name: 'Dictate into composer' }),
    ).toBeEnabled()

    const input = screen.getByRole('textbox', { name: 'Your question' })
    await waitFor(() =>
        expect(input).toHaveAttribute('contenteditable', 'true'),
    )
    const editor = EditorView.findFromDOM(input)!
    act(() =>
        editor.dispatch({ changes: { from: 0, insert: 'Typed follow-up' } }),
    )
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(fetchMock.mock.calls.map(([path]) => path)).toContain(
        `${conversation}/voice/room`,
    )
    expect(fetchMock.mock.calls.map(([path]) => path)).not.toContain(
        '/api/chat',
    )
    expect(input).toHaveAttribute('contenteditable', 'false')
    await act(async () => {
        resolveRelease(new Response(null, { status: 204 }))
        await release
    })
    expect(await screen.findByText('Typed follow-up answered.')).toBeVisible()
})

test.each(['snapshot resolves', 'worker times out', 'voice stops'])(
    'handles an interruption during a snapshot refresh when %s',
    async (outcome) => {
        const room = new Room()
        vi.spyOn(room, 'connect').mockResolvedValue(undefined)
        vi.spyOn(room, 'startAudio').mockResolvedValue(undefined)
        vi.spyOn(room, 'disconnect').mockResolvedValue(undefined)
        vi.spyOn(
            room.localParticipant,
            'setMicrophoneEnabled',
        ).mockResolvedValue(undefined)

        const publishData = vi
            .spyOn(room.localParticipant, 'publishData')
            .mockResolvedValue(undefined)

        sessionStorage.setItem('lootern-conversation', JSON.stringify(handle))
        const conversation = `/api/conversations/${handle.conversation_id}`
        const committed = completed()
        const turn = committed.turns[0]
        const initial = { ...committed, revision: 0, turns: [], attempt: null }
        let resolve!: (response: Response) => void

        const delayedSnapshot = new Promise<Response>((done) => {
            resolve = done
        })

        const snapshots = vi
            .fn<() => Promise<Response>>()
            .mockResolvedValueOnce(Response.json(initial))
            .mockReturnValueOnce(delayedSnapshot)

        vi.stubGlobal('fetch', (path: string) => {
            switch (path) {
                case '/api/voice':
                    return Promise.resolve(Response.json({ enabled: true }))
                case conversation:
                    return snapshots()
                case `${conversation}/voice`:
                    return Promise.resolve(
                        Response.json({
                            url: 'wss://voice.test',
                            token: 'token',
                            room: 'room',
                            worker: 'worker',
                        }),
                    )
                case `${conversation}/voice/room`:
                    return Promise.resolve(new Response(null, { status: 204 }))
                default:
                    return Promise.reject(new Error('Unexpected fetch request'))
            }
        })

        const user = userEvent.setup()
        render(<App createVoiceRoom={() => room} />)
        await user.click(
            await screen.findByRole('button', { name: 'Start voice' }),
        )
        await waitFor(() =>
            expect(room.listenerCount(RoomEvent.DataReceived)).toBe(1),
        )

        const interruption = {
            kind: 'transcript',
            submission_id: 'interruption',
            text: 'What about co-op?',
        }

        act(() => {
            workerEvent(room, {
                kind: 'transcript',
                submission_id: turn.submission_id,
                text: turn.message,
            })
            workerEvent(room, {
                kind: 'settled',
                submission_id: turn.submission_id,
            })
            workerEvent(room, { kind: 'speaking' })
            workerEvent(room, interruption)
        })

        expect(snapshots).toHaveBeenCalledTimes(2)
        expect(publishData).toHaveBeenCalledOnce()

        if (outcome === 'worker times out') {
            act(() =>
                workerEvent(room, {
                    kind: 'settled',
                    submission_id: interruption.submission_id,
                    message:
                        'The voice question timed out before it could be sent.',
                }),
            )
            expect(screen.getByRole('alert')).toHaveTextContent('timed out')
        }

        if (outcome === 'voice stops')
            await user.click(screen.getByRole('button', { name: 'Stop voice' }))

        await act(async () => {
            resolve(Response.json(committed))
            await delayedSnapshot
        })
        expect(screen.getByText(turn.answer)).toBeVisible()

        if (outcome === 'snapshot resolves') {
            expect(publishData).toHaveBeenCalledTimes(2)
            const receipt = publishData.mock.calls[1][0]
            expect(JSON.parse(new TextDecoder().decode(receipt))).toEqual({
                submission_id: interruption.submission_id,
                expected_revision: committed.revision,
            })
            expect(screen.getByText(interruption.text)).toBeVisible()
        } else {
            expect(publishData).toHaveBeenCalledOnce()
            expect(
                screen.queryByText(interruption.text),
            ).not.toBeInTheDocument()
        }
    },
)
