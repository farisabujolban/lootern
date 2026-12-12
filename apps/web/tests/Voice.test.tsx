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

test('voice starts only with an empty composer and stops without clearing the chat', async () => {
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

    let snapshot = completed()

    const fetchMock = vi.fn<typeof fetch>().mockImplementation((path) => {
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
                return Promise.resolve(new Response(null, { status: 204 }))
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
                changes: { from: 0, to: editor.state.doc.length, insert: text },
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
        expect(start).toBeDisabled()
        expect(
            screen.getByRole('button', { name: 'Dictate into composer' }),
        ).toBeEnabled()
        await user.click(start)
    }

    expect(fetchMock.mock.calls.map(([path]) => path)).not.toContain(
        `${conversation}/voice`,
    )

    edit('')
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
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()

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

    const stop = screen.getByRole('button', { name: 'Stop voice' })
    expect(stop).toBeEnabled()
    await user.click(stop)

    expect(await screen.findByText(voiceTurn.answer)).toBeVisible()
    expect(disconnect).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: 'Start voice' })).toBeDisabled()
    expect(editor.state.doc.toString()).toBe('Draft while voice is active')
    expect(sessionStorage.getItem('lootern-conversation')).toBe(
        JSON.stringify(handle),
    )
    expect(screen.getByText(turn.message)).toBeVisible()
    expect(screen.getByText(turn.answer)).toBeVisible()
})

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
                return Promise.resolve(new Response(null, { status: 204 }))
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
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()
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
    expect(input).toHaveAttribute('contenteditable', 'true')
    const editor = EditorView.findFromDOM(input)!
    act(() =>
        editor.dispatch({ changes: { from: 0, insert: 'Typed follow-up' } }),
    )
    await user.click(screen.getByRole('button', { name: 'Ask Lootern' }))
    expect(await screen.findByText('Typed follow-up answered.')).toBeVisible()
})
