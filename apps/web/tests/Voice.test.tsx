import { EventEmitter } from 'node:events'
import { EditorView } from '@codemirror/view'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RoomEvent } from 'livekit-client'
import { expect, test, vi } from 'vitest'
import { z } from 'zod'
import App from '../src/App'
import type { Snapshot } from '../src/api'
import { completed, handle } from './clarification-fixtures'

const roomEvents = new EventEmitter()
const publishData = vi.fn().mockResolvedValue(undefined)

vi.mock('livekit-client', async (importOriginal) => ({
    ...(await importOriginal<typeof import('livekit-client')>()),
    Room: class {
        on(...args: Parameters<EventEmitter['on']>) {
            roomEvents.on(...args)

            return this
        }

        localParticipant = {
            publishData,
            setMicrophoneEnabled: vi.fn().mockResolvedValue(undefined),
            audioTrackPublications: new Map(),
        }
        connect = vi.fn().mockResolvedValue(undefined)
        startAudio = vi.fn().mockResolvedValue(undefined)
        disconnect = vi.fn().mockResolvedValue(undefined)
    },
}))

test('a transcript acknowledgment timeout reopens the composer while voice keeps listening', async () => {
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

    function workerEvent(event: Record<string, string>) {
        roomEvents.emit(
            RoomEvent.DataReceived,
            new TextEncoder().encode(JSON.stringify(event)),
            { identity: 'worker' },
            undefined,
            'lootern.voice',
        )
    }

    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Start voice' }))
    await waitFor(() =>
        expect(roomEvents.listenerCount(RoomEvent.DataReceived)).toBe(1),
    )
    act(() => {
        workerEvent({ kind: 'listening' })
        workerEvent({ kind: 'transcribing' })
        workerEvent({
            kind: 'transcript',
            submission_id: 'voice-turn',
            text: 'Compare games',
        })
    })

    expect(screen.getByText('Compare games')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()
    expect(publishData).toHaveBeenCalledOnce()

    act(() => {
        workerEvent({
            kind: 'settled',
            submission_id: 'voice-turn',
            message:
                'The voice question timed out before it could be sent. Try again or type your question.',
        })
        workerEvent({ kind: 'listening' })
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
