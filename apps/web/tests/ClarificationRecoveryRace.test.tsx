import { z } from 'zod'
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

const storedControls = z.looseObject({
    controls: z.array(
        z.looseObject({
            request: z.looseObject({ submission_id: z.string() }),
        }),
    ),
    unresolved: z.string().optional(),
})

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
                    answers.push(z.string().parse(options.body))

                    if (answers.length === 1)
                        return new Promise<Response>((resolve) => {
                            finishAnswer = resolve
                        })
                    server = completed()

                    return answerResponse(server)
                }

                cancellations.push(z.string().parse(options.body))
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

        const persisted = storedControls.parse(
            JSON.parse(sessionStorage.getItem(key)!),
        )

        expect(persisted.controls[0]).toMatchObject({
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

const noReceipts: NonNullable<Snapshot['outcomes']> = []

const cancellation = {
    ...control,
    operation: 'cancel' as const,
    request: {
        conversation_id: handle.conversation_id,
        clarification_id: request.clarification_id,
        submission_id: '66666666-6666-4666-8666-666666666666',
        expected_revision: 1,
    },
}

test('a retried cancellation conflict preserves restored answer recovery for manual retry', async () => {
    sessionStorage.setItem(
        key,
        JSON.stringify({
            controls: [control, cancellation],
            unresolved: cancellation.request.submission_id,
        }),
    )
    let server = waiting
    const posts: string[] = []
    vi.stubGlobal(
        'fetch',
        vi.fn(async (path: string, options?: RequestInit) => {
            await Promise.resolve()

            if (options?.method !== 'POST') return Response.json(server)
            posts.push(z.string().parse(options.body))

            if (path.endsWith('/answers')) {
                server = completed()

                return answerResponse(server)
            }

            server = accepted()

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
    render(<Harness />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(posts).toEqual([JSON.stringify(cancellation.request)])
    expect(JSON.parse(sessionStorage.getItem(key)!)).toMatchObject({
        unresolved: request.submission_id,
        controls: [{ request, accepted: true }],
    })
    await act(() => vi.advanceTimersByTimeAsync(2000))
    await act(async () => {
        fireEvent.click(
            screen.getByRole('button', { name: 'Check status and retry' }),
        )
        await Promise.resolve()
    })
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(posts).toEqual([
        JSON.stringify(cancellation.request),
        JSON.stringify(request),
    ])
    expect(screen.getByText('completed')).toBeVisible()
})

test.each([
    ['dispatch', accepted(), control, cancellation, true],
    ['active', accepted('active'), control, cancellation, false],
    ['completed', completed(), control, cancellation, false],
    [
        'missing receipt',
        { ...accepted(), outcomes: noReceipts },
        control,
        cancellation,
        false,
    ],
    [
        'conflicted answer',
        accepted(),
        { ...control, conflicted: true },
        cancellation,
        false,
    ],
    [
        'different attempt',
        accepted(),
        control,
        { ...cancellation, original: 'other' },
        false,
    ],
    [
        'different clarification',
        accepted(),
        control,
        {
            ...cancellation,
            request: { ...cancellation.request, clarification_id: 'other' },
            pending: { ...cancellation.pending, id: 'other' },
        },
        false,
    ],
] as const)(
    'restored obsolete cancellation only replays a matching answer needing dispatch: %s',
    async (_stage, snapshot, answer, cancel, dispatch) => {
        sessionStorage.setItem(
            key,
            JSON.stringify({
                controls: [answer, cancel],
                unresolved: cancel.request.submission_id,
            }),
        )
        const posts: string[] = []
        vi.stubGlobal(
            'fetch',
            vi.fn(async (_path, options?: RequestInit) => {
                await Promise.resolve()

                if (options?.method !== 'POST') return Response.json(snapshot)
                posts.push(z.string().parse(options.body))

                return answerResponse(completed())
            }),
        )
        render(<Harness initial={snapshot} />)
        await act(() => vi.advanceTimersByTimeAsync(5000))
        expect(posts).toEqual(dispatch ? [JSON.stringify(request)] : [])
    },
)
