import { useState } from 'react'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { ClarificationFlow } from '../src/components/chat/clarification-flow'
import {
    accepted,
    completed,
    control,
    handle,
    request,
    waiting,
} from './clarification-fixtures'
import type { Snapshot } from '../src/api'

const key = `lootern-clarification:${handle.conversation_id}`
beforeEach(() => {
    vi.useFakeTimers()
    sessionStorage.clear()
})
afterEach(() => vi.useRealTimers())

function Harness({ initial = waiting }: { initial?: Snapshot }) {
    const [snapshot, setSnapshot] = useState(initial)
    return (
        <>
            <p>{snapshot.attempt?.status}</p>
            <ClarificationFlow
                handle={handle}
                snapshot={snapshot}
                onSnapshot={setSnapshot}
            />
        </>
    )
}

function answerResponse(snapshot: Snapshot) {
    return Response.json({
        request_id: 'http',
        conversation_id: handle.conversation_id,
        submission_id: request.submission_id,
        revision: snapshot.revision,
        snapshot,
    })
}

test.each([
    [false, false],
    [false, true],
    [true, false],
    [true, true],
])(
    'an obsolete cancellation restores identical answer dispatch, reload=%s, manual=%s',
    async (reload, manual) => {
        sessionStorage.setItem(
            key,
            JSON.stringify({
                controls: [control],
                unresolved: request.submission_id,
            }),
        )
        let server = waiting
        let finishAnswer!: (response: Response) => void
        const answers: string[] = []
        const cancellations: string[] = []
        vi.stubGlobal(
            'fetch',
            vi.fn(async (path: string, options?: RequestInit) => {
                if (options?.method !== 'POST') return Response.json(server)
                if (path.endsWith('/answers')) {
                    answers.push(options.body as string)
                    if (answers.length === 1)
                        return new Promise<Response>((resolve) => {
                            finishAnswer = resolve
                        })
                    server = completed()
                    return answerResponse(server)
                }
                cancellations.push(options.body as string)
                // Cancellation read revision 1. Answer acceptance won the race,
                // but admission rejected dispatch before cancellation arrived.
                server = accepted('awaiting_dispatch')
                return Response.json(
                    {
                        request_id: 'cancel-conflict',
                        error: {
                            code: 'revision_conflict',
                            message: 'Refresh before submitting.',
                            retryable: false,
                        },
                    },
                    { status: 409 },
                )
            }),
        )
        const { unmount } = render(<Harness />)
        await act(() => vi.advanceTimersByTimeAsync(5000))
        expect(answers).toEqual([JSON.stringify(request)])
        await act(async () => {
            fireEvent.click(
                screen.getByRole('button', { name: 'Cancel request' }),
            )
            await Promise.resolve()
        })
        expect(cancellations).toHaveLength(1)
        expect(JSON.parse(cancellations[0])).toMatchObject({
            expected_revision: 1,
        })
        await act(async () => {
            finishAnswer(
                Response.json(
                    {
                        request_id: 'answer-admission',
                        error: {
                            code: 'concurrency_limit',
                            message: 'Try again.',
                            retryable: true,
                        },
                    },
                    { status: 429 },
                ),
            )
            await Promise.resolve()
        })
        expect(server.attempt!.continuation_status).toBe('awaiting_dispatch')
        expect(
            JSON.parse(sessionStorage.getItem(key)!).controls[0],
        ).toMatchObject({
            ...control,
            accepted: true,
        })
        if (reload) {
            unmount()
            render(<Harness initial={server} />)
        }
        if (manual) {
            await act(() => vi.advanceTimersByTimeAsync(2000))
            await act(async () => {
                fireEvent.click(
                    screen.getByRole('button', {
                        name: 'Check status and retry',
                    }),
                )
                await Promise.resolve()
            })
        }
        await act(() => vi.advanceTimersByTimeAsync(5000))
        expect(answers).toEqual([
            JSON.stringify(request),
            JSON.stringify(request),
        ])
        expect(cancellations).toHaveLength(1)
        expect(screen.getByText('completed')).toBeVisible()
        expect(JSON.parse(sessionStorage.getItem(key)!)).not.toHaveProperty(
            'unresolved',
        )
        await act(() => vi.advanceTimersByTimeAsync(60000))
        expect(answers).toHaveLength(2)
    },
)
