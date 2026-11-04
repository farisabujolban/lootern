import { z } from 'zod'
import { useState } from 'react'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import {
    ClarificationCard,
    SubmittedAnswers,
} from '../src/components/chat/clarification-card'
import {
    ClarificationFlow,
    recoveryAction,
} from '../src/components/chat/clarification-flow'
import { answerError, parsePending } from '../src/clarification-contract'
import { parseSnapshot, sendMessage } from '../src/api'
import type { Snapshot } from '../src/api'
import {
    accepted,
    completed,
    control,
    handle,
    pending,
    request,
    waiting,
} from './clarification-fixtures'

const storedControls = z.looseObject({
    controls: z.array(
        z.looseObject({
            request: z.looseObject({ submission_id: z.string() }),
        }),
    ),
    unresolved: z.string().optional(),
})
const fetchMock = vi.fn<typeof fetch>()
beforeEach(() => {
    sessionStorage.clear()
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.useRealTimers())
function saved() {
    sessionStorage.setItem(
        `lootern-clarification:${handle.conversation_id}`,
        JSON.stringify({
            controls: [control],
            unresolved: request.submission_id,
        }),
    )
}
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
function envelope(snapshot: Snapshot, id = request.submission_id) {
    return {
        request_id: 'http',
        conversation_id: handle.conversation_id,
        submission_id: id,
        revision: snapshot.revision,
        snapshot,
    }
}

function retainedClarifications(currentControls: number) {
    const turns = Array.from({ length: 10 }, (_, index) => ({
        ...completed().turns[0],
        submission_id: `retained-${index}`,
        revision: (index + 1) * 7,
    }))
    const controls = [
        ...turns.map((turn) => turn.submission_id),
        control.original,
    ].flatMap((original, index) =>
        Array.from(
            { length: index < 10 ? 3 : currentControls },
            (_, round) => ({
                ...control,
                original,
                accepted: true,
                pending: { ...pending, round: round + 1 },
                request: { ...request, submission_id: `${original}-${round}` },
            }),
        ),
    )
    const snapshot: Snapshot = {
        ...waiting,
        revision: 75,
        turns,
        attempt: {
            ...waiting.attempt!,
            status:
                currentControls === 3 ? 'running' : 'awaiting_clarification',
            continuation_status: currentControls === 3 ? 'active' : null,
            clarification: {
                ...pending,
                round: 3,
                questions: [pending.questions[0]],
            },
        },
    }
    return { controls, snapshot }
}

test.each(['answer', 'cancel'] as const)(
    'restores a third-round %s with ten retained three-round turns and retries its exact request',
    async (operation) => {
        vi.useFakeTimers()
        const { controls, snapshot } = retainedClarifications(
            operation === 'answer' ? 2 : 3,
        )
        const key = `lootern-clarification:${handle.conversation_id}`
        sessionStorage.setItem(key, JSON.stringify({ controls }))
        const posts: string[] = []
        fetchMock.mockImplementation(async (_path, options) => {
            await Promise.resolve()
            if (options?.method !== 'POST') return Response.json(snapshot)
            posts.push(z.string().parse(options.body))
            if (posts.length === 1) return new Promise<Response>(() => {})
            const body = z
                .object({ submission_id: z.string() })
                .parse(JSON.parse(posts[0]))
            const final = {
                ...completed(body.submission_id),
                revision: snapshot.revision + 2,
                turns: [
                    ...snapshot.turns.slice(1),
                    {
                        ...completed().turns[0],
                        revision: snapshot.revision + 2,
                    },
                ],
            }
            return Response.json(envelope(final, body.submission_id))
        })
        const { unmount } = render(<Harness initial={snapshot} />)
        await act(async () => {
            if (operation === 'answer') {
                fireEvent.click(screen.getByRole('radio', { name: 'Linux' }))
                fireEvent.click(
                    screen.getByRole('button', { name: 'Submit answers' }),
                )
            } else {
                fireEvent.click(
                    screen.getByRole('button', { name: 'Cancel request' }),
                )
            }
            await Promise.resolve()
        })
        expect(posts).toHaveLength(1)
        const frozen = storedControls.parse(
            JSON.parse(sessionStorage.getItem(key)!),
        )
        expect(frozen.controls).toHaveLength(operation === 'answer' ? 33 : 34)
        expect(frozen.controls.at(-1)?.request).toEqual(JSON.parse(posts[0]))
        expect(frozen.unresolved).toBe(
            frozen.controls.at(-1)?.request.submission_id,
        )
        unmount()
        render(<Harness initial={snapshot} />)
        expect(screen.queryByRole('alert')).toBeNull()
        expect(
            screen.getAllByRole('region', {
                name: 'Submitted clarification answers',
            }),
        ).toHaveLength(controls.length)
        await act(() => vi.advanceTimersByTimeAsync(5000))
        expect(posts).toEqual([posts[0], posts[0]])
        expect(screen.getByText('completed')).toBeVisible()
    },
)

test('bounds persisted controls while preserving the unresolved cancellation across reload', async () => {
    vi.useFakeTimers()
    const { controls, snapshot } = retainedClarifications(3)
    // A prior cancellation lost before acceptance can coexist with the answers.
    const prior = {
        ...control,
        operation: 'cancel',
        request: {
            conversation_id: handle.conversation_id,
            clarification_id: pending.id,
            expected_revision: snapshot.revision,
            submission_id: 'prior-cancel',
        },
    }
    const key = `lootern-clarification:${handle.conversation_id}`
    sessionStorage.setItem(
        key,
        JSON.stringify({
            controls: [...controls, prior],
            unresolved: prior.request.submission_id,
        }),
    )
    const posts: string[] = []
    fetchMock.mockImplementation(async (_path, options) => {
        await Promise.resolve()
        if (options?.method !== 'POST') return Response.json(snapshot)
        posts.push(z.string().parse(options.body))
        return new Promise<Response>(() => {})
    })
    const { unmount } = render(<Harness initial={snapshot} />)
    await act(async () => {
        fireEvent.click(screen.getByRole('button', { name: 'Cancel request' }))
        await Promise.resolve()
    })
    expect(posts).toHaveLength(1)
    const frozen = storedControls.parse(
        JSON.parse(sessionStorage.getItem(key)!),
    )
    expect(frozen.controls).toHaveLength(34)
    expect(
        frozen.controls.some(
            (c) =>
                c.request.submission_id === controls[0].request.submission_id,
        ),
    ).toBe(false)
    expect(frozen.controls.at(-1)?.request).toEqual(JSON.parse(posts[0]))
    expect(frozen.unresolved).toBe(
        frozen.controls.at(-1)?.request.submission_id,
    )
    unmount()
    render(<Harness initial={snapshot} />)
    expect(screen.queryByRole('alert')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(posts).toEqual([posts[0], posts[0]])
})

test('uses the installed questionnaire with explicit submission, bounds, navigation, skips, and exact IDs', async () => {
    const submit = vi.fn()
    const user = userEvent.setup()
    render(
        <ClarificationCard
            pending={pending}
            disabled={false}
            onSubmit={submit}
            onDraft={() => {}}
        />,
    )
    expect(screen.getByRole('group', { name: 'Which platform?' })).toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('required')
    await user.click(screen.getByRole('radio', { name: 'Linux' }))
    expect(submit).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.click(screen.getByRole('checkbox', { name: 'Adventure' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('alert')).toHaveTextContent('2 to 2')
    await user.click(screen.getByRole('checkbox', { name: 'Action' }))
    await user.click(screen.getByRole('checkbox', { name: 'Casual' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('alert')).toHaveTextContent('2 to 2')
    await user.click(screen.getByRole('checkbox', { name: 'Casual' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.type(
        screen.getByRole('textbox', { name: 'Any details?' }),
        'more than ten characters',
    )
    expect(
        screen.getByRole('textbox', { name: 'Any details?' }),
    ).toHaveTextContent('more than')
    await user.clear(screen.getByRole('textbox', { name: 'Any details?' }))
    await user.type(
        screen.getByRole('textbox', { name: 'Any details?' }),
        'short{Enter}',
    )
    expect(submit).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.click(screen.getByRole('button', { name: 'Skip' }))
    expect(submit).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))
    expect(submit).toHaveBeenCalledOnce()
    expect(submit.mock.calls[0]?.[0]).toEqual(
        request.answers.map((answer) =>
            answer.question_id === 'detail'
                ? { ...answer, text: 'short\n' }
                : answer,
        ),
    )
})

test('records explicit skips separately from omitted answers and renders HTML-like content literally', () => {
    render(
        <SubmittedAnswers
            pending={{
                ...pending,
                questions: [
                    ...pending.questions,
                    {
                        id: 'omitted',
                        prompt: '<script>unsafe</script>',
                        kind: 'freeform',
                        required: false,
                    },
                ],
            }}
            answers={request.answers}
        />,
    )
    expect(screen.getByText('Skipped')).toBeVisible()
    expect(screen.getByText('Not answered')).toBeVisible()
    expect(screen.getByText('<script>unsafe</script>')).toBeVisible()
    expect(document.querySelector('script')).toBeNull()
    expect(screen.queryByRole('textbox')).toBeNull()
})

const prototypeQuestionIds = [
    'constructor',
    'toString',
    'hasOwnProperty',
    'valueOf',
    '__proto__',
]

test.each(prototypeQuestionIds)(
    'submits a valid restored answer for question ID %s',
    async (id) => {
        const submit = vi.fn()
        const user = userEvent.setup()
        const answers = [{ ...request.answers[2], question_id: id }]
        render(
            <ClarificationCard
                pending={parsePending({
                    ...pending,
                    questions: [{ ...pending.questions[2], id }],
                })}
                initialAnswers={answers}
                disabled={false}
                onSubmit={submit}
                onDraft={() => {}}
            />,
        )
        await user.click(screen.getByRole('button', { name: 'Submit answers' }))
        expect(submit).toHaveBeenCalledExactlyOnceWith(answers)
        expect(screen.queryByRole('alert')).toBeNull()
    },
)

test.each(prototypeQuestionIds)(
    'renders and clears only real validation errors for question ID %s',
    async (id) => {
        const submit = vi.fn()
        const draft = vi.fn()
        const user = userEvent.setup()
        render(
            <ClarificationCard
                pending={parsePending({
                    ...pending,
                    questions: [{ ...pending.questions[2], id }],
                })}
                disabled={false}
                onSubmit={submit}
                onDraft={draft}
            />,
        )
        const input = screen.getByRole('textbox', { name: 'Any details?' })
        expect(input).not.toHaveAttribute('aria-invalid', 'true')
        expect(screen.queryByRole('alert')).toBeNull()
        await user.click(screen.getByRole('button', { name: 'Submit answers' }))
        expect(submit).not.toHaveBeenCalled()
        expect(screen.getByRole('alert')).toHaveTextContent(
            'Answer this required question.',
        )
        expect(input).toHaveAttribute('aria-invalid', 'true')
        await user.type(input, 'short')
        expect(input).not.toHaveAttribute('aria-invalid', 'true')
        expect(screen.queryByRole('alert')).toBeNull()
        const answers = [{ ...request.answers[2], question_id: id }]
        expect(draft).toHaveBeenLastCalledWith(answers)
        await user.click(screen.getByRole('button', { name: 'Submit answers' }))
        expect(submit).toHaveBeenCalledExactlyOnceWith(answers)
        expect(screen.queryByRole('alert')).toBeNull()
    },
)

test.each([
    [waiting, 'retry'],
    [accepted(), 'dispatch'],
    [accepted('active'), 'observe'],
    [completed(), 'settled'],
    [{ ...waiting, revision: 9 }, 'obsolete'],
    [
        {
            ...waiting,
            attempt: {
                ...waiting.attempt!,
                clarification: { ...pending, id: 'replacement' },
            },
        },
        'obsolete',
    ],
    ...(['cancelled', 'expired', 'failed'] as const).map(
        (status) =>
            [
                {
                    ...waiting,
                    attempt: {
                        ...waiting.attempt!,
                        status,
                        clarification: null,
                    },
                },
                'obsolete',
            ] as const,
    ),
] as const)(
    'reconciles snapshots without confusing acceptance, dispatch, execution, and completion (%s)',
    (snapshot, action) => {
        expect(recoveryAction(snapshot, control)).toBe(action)
    },
)

test('recovers a lost response after acceptance and retries the identical persisted payload for dispatch', async () => {
    vi.useFakeTimers()
    saved()
    const posts: string[] = []
    fetchMock.mockImplementation(async (_path, options) => {
        await Promise.resolve()
        if (options?.method === 'POST') {
            if (typeof options.body !== 'string')
                throw new Error('Missing body')
            posts.push(options.body)
            return Response.json(envelope(completed()))
        }
        return Response.json(accepted())
    })
    render(<Harness initial={accepted()} />)
    await act(() => Promise.resolve())
    expect(
        screen.getByRole('region', { name: 'Submitted clarification answers' }),
    ).toBeVisible()
    expect(screen.queryByRole('radio')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(posts).toEqual([JSON.stringify(request)])
    expect(screen.getByText('completed')).toBeVisible()
    expect(
        sessionStorage.getItem(
            `lootern-clarification:${handle.conversation_id}`,
        ),
    ).toContain(request.submission_id)
})

test.each(['before', 'accepted', 'active', 'completed'] as const)(
    'recovers a refresh/lost response %s without replacing or double-dispatching the request',
    async (stage) => {
        vi.useFakeTimers()
        saved()
        const initial =
            stage === 'before'
                ? waiting
                : stage === 'accepted'
                  ? accepted()
                  : stage === 'active'
                    ? accepted('active')
                    : completed()
        fetchMock.mockImplementation((_path, options) =>
            Promise.resolve(
                options?.method === 'POST'
                    ? Response.json(envelope(completed()))
                    : Response.json(completed()),
            ),
        )
        render(<Harness initial={initial} />)
        await act(() => Promise.resolve())
        await act(() => vi.advanceTimersByTimeAsync(5000))
        const posts = fetchMock.mock.calls.filter(
            ([, options]) => options?.method === 'POST',
        )
        expect(posts).toHaveLength(
            stage === 'before' || stage === 'accepted' ? 1 : 0,
        )
        if (posts.length)
            expect(posts[0]?.[1]?.body).toBe(JSON.stringify(request))
        expect(screen.getByText('completed')).toBeVisible()
    },
)

test('server validation preserves the draft and enables a corrected explicit submission', async () => {
    const user = userEvent.setup()
    const one = {
        ...waiting,
        attempt: {
            ...waiting.attempt!,
            clarification: { ...pending, questions: [pending.questions[0]] },
        },
    }
    fetchMock.mockImplementation((_path, options) =>
        Promise.resolve(
            options?.method === 'POST'
                ? Response.json(
                      {
                          request_id: 'bad',
                          error: {
                              code: 'invalid_clarification_answers',
                              message: 'Server says correct this.',
                              retryable: false,
                          },
                      },
                      { status: 422 },
                  )
                : Response.json(one),
        ),
    )
    render(<Harness initial={one} />)
    await user.click(screen.getByRole('radio', { name: 'Linux' }))
    await user.dblClick(screen.getByRole('button', { name: 'Submit answers' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
        'Server says correct this.',
    )
    expect(screen.getByRole('radio', { name: 'Linux' })).toBeChecked()
    expect(screen.getByRole('button', { name: 'Submit answers' })).toBeEnabled()
    expect(
        fetchMock.mock.calls.filter(
            ([, options]) => options?.method === 'POST',
        ),
    ).toHaveLength(1)
})

test('invalidates a replaced or accepted questionnaire', async () => {
    const onSnapshot = vi.fn()
    const { rerender } = render(
        <ClarificationFlow
            handle={handle}
            snapshot={waiting}
            onSnapshot={onSnapshot}
        />,
    )
    await userEvent.click(screen.getByRole('radio', { name: 'Linux' }))
    const replacement = {
        ...waiting,
        revision: 3,
        attempt: {
            ...waiting.attempt!,
            clarification: {
                ...pending,
                id: 'different',
                questions: [
                    { ...pending.questions[0], prompt: 'New platform?' },
                ],
            },
        },
    }
    rerender(
        <ClarificationFlow
            handle={handle}
            snapshot={replacement}
            onSnapshot={onSnapshot}
        />,
    )
    expect(screen.getByRole('radio', { name: 'Linux' })).not.toBeChecked()
    rerender(
        <ClarificationFlow
            handle={handle}
            snapshot={accepted('active')}
            onSnapshot={onSnapshot}
        />,
    )
    expect(screen.queryByRole('radio')).toBeNull()
})

test('pending API responses and snapshots retain questionnaires and dispatch evidence', async () => {
    fetchMock.mockResolvedValue(
        Response.json(envelope(waiting, control.original)),
    )
    expect(
        await sendMessage('Compare games', handle, {
            message: 'Compare games',
            submission_id: control.original,
            expected_revision: 0,
        }),
    ).toMatchObject({ snapshot: { attempt: { clarification: pending } } })
    expect(parseSnapshot(accepted()).attempt?.continuation_status).toBe(
        'awaiting_dispatch',
    )
    expect(() =>
        parsePending({
            ...pending,
            questions: [pending.questions[0], pending.questions[0]],
        }),
    ).toThrow()
    expect(answerError(pending.questions[0])).toContain('required')
})

test('a corrupt unresolved payload blocks transport instead of creating a replacement submission', async () => {
    sessionStorage.setItem(
        `lootern-clarification:${handle.conversation_id}`,
        '{bad',
    )
    render(<Harness />)
    await waitFor(() => expect(screen.getByRole('alert')).toBeVisible())
    expect(fetchMock).not.toHaveBeenCalled()
    expect(
        sessionStorage.getItem(
            `lootern-clarification:${handle.conversation_id}`,
        ),
    ).toBe('{bad')
})

test('admission rejection accepts answers once and an identical retry dispatches continuation', async () => {
    vi.useFakeTimers()
    saved()
    const posts: string[] = []
    fetchMock.mockImplementation(async (_path, options) => {
        await Promise.resolve()
        if (options?.method !== 'POST') return Response.json(accepted())
        if (typeof options.body !== 'string') throw new Error('Missing payload')
        posts.push(options.body)
        return posts.length === 1
            ? Response.json(
                  {
                      request_id: 'busy',
                      error: {
                          code: 'concurrency_limit',
                          message: 'Busy.',
                          retryable: true,
                      },
                  },
                  { status: 429 },
              )
            : Response.json(envelope(completed()))
    })
    render(<Harness />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(
        screen.getByText('Answers accepted. Waiting to continue your request.'),
    ).toBeVisible()
    expect(screen.queryByRole('radio')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(posts).toEqual([JSON.stringify(request), JSON.stringify(request)])
    expect(screen.getByText('completed')).toBeVisible()
})

test('an unknown response and failed reconciliation keep the frozen request locked', async () => {
    vi.useFakeTimers()
    saved()
    fetchMock.mockRejectedValue(new TypeError('Disconnected'))
    render(<Harness />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(screen.getByRole('alert')).toHaveTextContent('Disconnected')
    expect(screen.getByRole('radio', { name: 'Linux' })).toBeDisabled()
    const before = fetchMock.mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(60000))
    expect(fetchMock).toHaveBeenCalledTimes(before)
    expect(
        JSON.parse(
            sessionStorage.getItem(
                `lootern-clarification:${handle.conversation_id}`,
            )!,
        ),
    ).toMatchObject({
        unresolved: request.submission_id,
        controls: [{ request }],
    })
})

test('active continuation is observed with bounded polling and no POST', async () => {
    vi.useFakeTimers()
    saved()
    fetchMock.mockImplementation(() =>
        Promise.resolve(Response.json(accepted('active'))),
    )
    render(<Harness initial={accepted('active')} />)
    for (let i = 0; i < 20; i++)
        await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(fetchMock).toHaveBeenCalledTimes(12)
    expect(
        fetchMock.mock.calls.every(([, options]) => options?.method === 'GET'),
    ).toBe(true)
    expect(
        screen.getByRole('button', { name: 'Check status and retry' }),
    ).toBeEnabled()
})

test('Retry-After delays retry without changing submitted content', async () => {
    vi.useFakeTimers()
    saved()
    let posts = 0
    fetchMock.mockImplementation(async (_path, options) => {
        await Promise.resolve()
        if (options?.method !== 'POST') return Response.json(waiting)
        posts++
        return Response.json(
            {
                request_id: 'rate',
                error: {
                    code: 'rate_limited',
                    message: 'Wait.',
                    retryable: true,
                },
            },
            { status: 429, headers: { 'Retry-After': '30' } },
        )
    })
    render(<Harness />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(posts).toBe(1)
    await act(() => vi.advanceTimersByTimeAsync(29000))
    expect(posts).toBe(1)
    await act(() => vi.advanceTimersByTimeAsync(1000))
    expect(posts).toBe(2)
})

test('expiration removes pending controls and announces the terminal outcome', async () => {
    vi.useFakeTimers()
    const expiring = {
        ...waiting,
        attempt: {
            ...waiting.attempt!,
            clarification: {
                ...pending,
                expires_at: new Date(Date.now() + 1000).toISOString(),
            },
        },
    }
    fetchMock.mockResolvedValue(
        Response.json({
            ...waiting,
            revision: 2,
            attempt: {
                ...waiting.attempt!,
                status: 'expired',
                clarification: null,
            },
        }),
    )
    render(<Harness initial={expiring} />)
    await act(() => vi.advanceTimersByTimeAsync(1100))
    expect(
        screen.getByText('The clarification expired. Send your request again.'),
    ).toBeVisible()
    expect(screen.queryByRole('radio')).toBeNull()
})

test('cancels an accepted continuation and retains the submitted answers', async () => {
    saved()
    let snapshot = accepted('active')
    fetchMock.mockImplementation(async (_path, options) => {
        await Promise.resolve()
        if (options?.method !== 'POST') return Response.json(snapshot)
        if (typeof options.body !== 'string')
            throw new Error('Missing cancellation')
        const body = JSON.parse(options.body) as { submission_id: string }
        snapshot = {
            ...snapshot,
            revision: 3,
            attempt: {
                ...snapshot.attempt!,
                status: 'cancelled',
                clarification: null,
                continuation_status: null,
            },
            outcomes: [
                ...snapshot.outcomes!.map((o) => ({
                    ...o,
                    status: 'cancelled' as const,
                })),
                {
                    ...snapshot.outcomes![0],
                    operation: 'cancel',
                    submission_id: body.submission_id,
                    accepted_revision: 3,
                    status: 'cancelled',
                },
            ],
        }
        return Response.json(envelope(snapshot, body.submission_id))
    })
    render(<Harness initial={snapshot} />)
    await userEvent.click(
        screen.getByRole('button', { name: 'Cancel request' }),
    )
    expect(
        await screen.findByText(
            'Request cancelled. Your completed conversation is preserved.',
        ),
    ).toBeVisible()
    expect(screen.queryByRole('radio')).toBeNull()
    expect(
        fetchMock.mock.calls.filter(
            ([, options]) => options?.method === 'POST',
        ),
    ).toHaveLength(1)
})

test.each([
    [waiting, 1, 'retry'],
    [accepted(), 2, 'retry'],
    [accepted('active'), 2, 'retry'],
    [accepted('active'), 1, 'obsolete'],
    [{ ...accepted(), revision: 3 }, 2, 'obsolete'],
    [{ ...accepted(), attempt: null }, 2, 'obsolete'],
    [
        {
            ...accepted(),
            attempt: { ...accepted().attempt!, submission_id: 'replacement' },
        },
        2,
        'obsolete',
    ],
    [
        {
            ...accepted(),
            attempt: {
                ...accepted().attempt!,
                clarification: { ...pending, id: 'replacement' },
            },
        },
        2,
        'obsolete',
    ],
    [
        {
            ...accepted(),
            attempt: { ...accepted().attempt!, clarification: null },
        },
        2,
        'obsolete',
    ],
    ...(['completed', 'cancelled', 'expired', 'failed'] as const).map(
        (status) =>
            [
                {
                    ...accepted(),
                    attempt: { ...accepted().attempt!, status },
                },
                2,
                'obsolete',
            ] as const,
    ),
] as const)(
    'reconciles an unreceipted cancellation only against its saved target (%s, revision %s)',
    (snapshot, revision, action) => {
        const cancellation = {
            ...control,
            operation: 'cancel' as const,
            request: {
                conversation_id: handle.conversation_id,
                clarification_id: pending.id,
                submission_id: '66666666-6666-4666-8666-666666666666',
                expected_revision: revision,
            },
        }
        expect(recoveryAction(snapshot, cancellation)).toBe(action)
        expect(
            recoveryAction(snapshot, { ...cancellation, conflicted: true }),
        ).toBe('observe')
        expect(
            recoveryAction(
                {
                    ...snapshot,
                    outcomes: [
                        {
                            ...accepted().outcomes![0],
                            operation: 'cancel',
                            submission_id: cancellation.request.submission_id,
                            status: 'cancelled',
                        },
                    ],
                },
                cancellation,
            ),
        ).toBe('settled')
    },
)

test.each([
    ['active', false],
    ['awaiting_dispatch', false],
    ['active', true],
    ['awaiting_dispatch', true],
] as const)(
    'retries a cancellation lost before reaching the server during %s, remount=%s',
    async (continuation, remount) => {
        vi.useFakeTimers()
        saved()
        const snapshot = accepted(continuation)
        const posts: { path: unknown; body: string }[] = []
        fetchMock.mockImplementation(async (path, options) => {
            await Promise.resolve()
            if (options?.method !== 'POST') return Response.json(snapshot)
            if (typeof options.body !== 'string')
                throw new Error('Missing cancellation')
            posts.push({ path, body: options.body })
            if (posts.length === 1) throw new TypeError('Disconnected')
            const body = z
                .object({ submission_id: z.string() })
                .parse(JSON.parse(z.string().parse(options.body)))
            const cancelled: Snapshot = {
                ...snapshot,
                revision: 3,
                attempt: {
                    ...snapshot.attempt!,
                    status: 'cancelled',
                    clarification: null,
                    continuation_status: null,
                },
                outcomes: [
                    ...snapshot.outcomes!.map((o) => ({
                        ...o,
                        status: 'cancelled' as const,
                    })),
                    {
                        ...snapshot.outcomes![0],
                        operation: 'cancel',
                        submission_id: body.submission_id,
                        accepted_revision: 3,
                        status: 'cancelled',
                    },
                ],
            }
            return Response.json(envelope(cancelled, body.submission_id))
        })
        const { unmount } = render(<Harness initial={snapshot} />)
        await act(async () => {
            fireEvent.click(
                screen.getByRole('button', { name: 'Cancel request' }),
            )
            await Promise.resolve()
        })
        expect(posts).toHaveLength(1)
        const frozen = z
            .object({ submission_id: z.string() })
            .parse(JSON.parse(posts[0].body))
        expect(
            JSON.parse(
                sessionStorage.getItem(
                    `lootern-clarification:${handle.conversation_id}`,
                )!,
            ),
        ).toMatchObject({
            unresolved: frozen.submission_id,
            controls: [
                { ...control, accepted: true },
                { operation: 'cancel', request: frozen },
            ],
        })
        if (remount) {
            unmount()
            render(<Harness initial={snapshot} />)
        }
        await act(() => vi.advanceTimersByTimeAsync(5000))
        expect(posts).toHaveLength(2)
        expect(posts[1]).toEqual(posts[0])
        expect(String(posts[1].path)).toContain('/clarification/cancel')
        expect(
            screen.getByText(
                'Request cancelled. Your completed conversation is preserved.',
            ),
        ).toBeVisible()
        expect(
            screen.getByRole('region', {
                name: 'Submitted clarification answers',
            }),
        ).toBeVisible()
        expect(
            JSON.parse(
                sessionStorage.getItem(
                    `lootern-clarification:${handle.conversation_id}`,
                )!,
            ),
        ).not.toHaveProperty('unresolved')
        await act(() => vi.advanceTimersByTimeAsync(60000))
        expect(posts).toHaveLength(2)
    },
)

test('an accepted round is non-interactive when a subsequent clarification arrives', async () => {
    saved()
    const onSnapshot = vi.fn()
    const second = {
        ...accepted(),
        revision: 3,
        attempt: {
            ...waiting.attempt!,
            clarification: { ...pending, id: 'next-questionnaire', round: 2 },
            status: 'awaiting_clarification' as const,
        },
        outcomes: accepted().outcomes!.map((o) => ({
            ...o,
            status: 'awaiting_clarification' as const,
        })),
    }
    render(
        <ClarificationFlow
            handle={handle}
            snapshot={second}
            onSnapshot={onSnapshot}
        />,
    )
    expect(
        await screen.findByRole('region', {
            name: 'Submitted clarification answers',
        }),
    ).toContainHTML('Skipped')
    expect(screen.getByRole('radio', { name: 'Linux' })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: 'Linux' })).toBeEnabled()
    expect(fetchMock).not.toHaveBeenCalled()
})

test.each(['revision_conflict', 'submission_conflict'] as const)(
    'reconciles %s before deciding whether editing is safe',
    async (code) => {
        vi.useFakeTimers()
        saved()
        fetchMock.mockImplementation(async (_path, options) => {
            await Promise.resolve()
            if (options?.method !== 'POST')
                return Response.json(
                    code === 'revision_conflict'
                        ? { ...waiting, revision: 2 }
                        : accepted('active'),
                )
            return Response.json(
                {
                    request_id: 'conflict',
                    error: { code, message: 'Conflict.', retryable: false },
                },
                { status: 409 },
            )
        })
        render(<Harness />)
        await act(() => vi.advanceTimersByTimeAsync(5000))
        expect(screen.getByRole('alert')).toHaveTextContent('Conflict.')
        if (code === 'revision_conflict')
            expect(screen.getByRole('radio', { name: 'Linux' })).toBeEnabled()
        else
            expect(
                screen.queryByRole('region', {
                    name: 'Submitted clarification answers',
                }),
            ).toBeNull()
        await act(() => vi.advanceTimersByTimeAsync(60000))
        expect(
            fetchMock.mock.calls.filter(
                ([, options]) => options?.method === 'POST',
            ),
        ).toHaveLength(1)
    },
)

test('reset/unmount fences a late lost response and never recreates its recovery data', async () => {
    vi.useFakeTimers()
    saved()
    let reject!: (reason: Error) => void
    fetchMock.mockImplementation(
        () =>
            new Promise<Response>((_resolve, fail) => {
                reject = fail
            }),
    )
    const { unmount } = render(<Harness />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(fetchMock).toHaveBeenCalledOnce()
    unmount()
    sessionStorage.clear()
    await act(async () => {
        reject(new TypeError('Late response loss'))
        await Promise.resolve()
    })
    expect(fetchMock).toHaveBeenCalledOnce()
    expect(sessionStorage.length).toBe(0)
})

test('original chat replay accepts a completed turn after clarification revision changes', async () => {
    fetchMock.mockResolvedValue(Response.json(completed().turns[0]))
    expect(
        await sendMessage('Compare games', handle, {
            submission_id: control.original,
            expected_revision: 0,
            message: 'Compare games',
        }),
    ).toMatchObject({ answer: 'Completed comparison.', revision: 3 })
})

test('a corrupt saved draft cannot crash or submit the restored questionnaire', async () => {
    sessionStorage.setItem(
        `lootern-clarification:${handle.conversation_id}`,
        JSON.stringify({
            controls: [],
            draft: { id: pending.id, answers: null },
        }),
    )
    render(<Harness />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
        'Invalid saved clarification draft',
    )
    expect(screen.queryByRole('radio')).toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
})
