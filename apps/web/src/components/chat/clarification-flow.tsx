import { z } from 'zod'
import { useEffect, useEffectEvent, useRef, useState } from 'react'
import {
    cancelClarification,
    getConversation,
    RequestError,
    submitClarification,
} from '@/api'
import type { Handle, Snapshot } from '@/api'
import { answerError, pendingSchema } from '@/clarification-contract'
import type {
    Answer,
    AnswerRequest,
    CancelRequest,
    PendingClarification,
} from '@/clarification-contract'
import { ClarificationCard, SubmittedAnswers } from './clarification-card'
import { Button } from '@/components/ui/button'

type SavedControl = {
    pending: PendingClarification
    original: string
    accepted: boolean
    conflicted?: boolean
} & (
    | { operation: 'answer'; request: AnswerRequest }
    | { operation: 'cancel'; request: CancelRequest }
)

type Saved = {
    controls: SavedControl[]
    unresolved?: string
    draft?: { id: string; answers: Answer[] }
}

// Ten retained turns and the current attempt can each have three answers.
// Leave one more slot for a cancellation of the current attempt.
const maxSavedControls = (10 + 1) * 3 + 1

const storageKey = (handle: Handle) =>
    `lootern-clarification:${handle.conversation_id}`

const answerSchema = z
    .object({
        question_id: z.string(),
        text: z.string().nullish(),
        choice_ids: z.array(z.string()).optional(),
        skipped: z.boolean().optional(),
    })
    .passthrough()

const requestFields = {
    conversation_id: z.string(),
    clarification_id: z.string(),
    submission_id: z.string(),
    expected_revision: z.number().refine(Number.isSafeInteger),
}

const answerRequestSchema = z
    .object({
        ...requestFields,
        answers: z.array(answerSchema).max(8),
    })
    .passthrough()

// Preserve the stored request's key order so retries send identical JSON bytes.
const savedAnswerRequest = z.custom<AnswerRequest>(
    (value) => answerRequestSchema.safeParse(value).success,
)

const savedCancelRequest = z.custom<CancelRequest>(
    (value) => z.object(requestFields).safeParse(value).success,
)

const controlFields = {
    pending: pendingSchema,
    original: z.string(),
    accepted: z.boolean(),
    conflicted: z.boolean().optional(),
}

const savedSchema = z
    .object({
        controls: z
            .array(
                z.discriminatedUnion('operation', [
                    z
                        .object({
                            ...controlFields,
                            operation: z.literal('answer'),
                            request: savedAnswerRequest,
                        })
                        .passthrough(),
                    z
                        .object({
                            ...controlFields,
                            operation: z.literal('cancel'),
                            request: savedCancelRequest,
                        })
                        .passthrough(),
                ]),
            )
            .max(maxSavedControls),
        unresolved: z.string().optional(),
        // Drafts can be incomplete. Validate their shape independently of the
        // question rules used for already submitted answers.
        draft: z
            .object({ id: z.string(), answers: z.array(answerSchema).max(8) })
            .passthrough()
            .optional(),
    })
    .passthrough()

function readSaved(handle: Handle): Saved {
    const text = sessionStorage.getItem(storageKey(handle))

    if (!text) return { controls: [] }
    // A corrupt recovery record must not become a new submission identity.
    const parsed = savedSchema.safeParse(JSON.parse(text))

    if (!parsed.success) {
        const draftInvalid = parsed.error.issues.some(
            (issue) => issue.path[0] === 'draft',
        )

        throw new Error(
            draftInvalid
                ? 'Invalid saved clarification draft. Reset the chat to continue safely.'
                : 'Invalid saved clarification. Reset the chat to continue safely.',
        )
    }

    const value = parsed.data

    for (const control of value.controls) {
        if (control.request.conversation_id !== handle.conversation_id)
            throw new Error(
                'Invalid saved clarification. Reset the chat to continue safely.',
            )

        if (control.request.clarification_id !== control.pending.id)
            throw new Error('Invalid saved clarification.')

        if (control.operation === 'answer') {
            const answers = control.request.answers

            if (
                control.pending.questions.some((q) =>
                    answerError(
                        q,
                        answers.find((a) => a.question_id === q.id),
                    ),
                )
            )
                throw new Error('Invalid saved answers.')
        }
    }

    if (
        value.unresolved &&
        !value.controls.some(
            (c) => c.request.submission_id === value.unresolved,
        )
    )
        throw new Error('Missing saved submission.')

    return value
}

export type RecoveryAction =
    'retry' | 'dispatch' | 'observe' | 'settled' | 'obsolete'

export function recoveryAction(
    snapshot: Snapshot,
    control: SavedControl,
): RecoveryAction {
    if (control.conflicted) return 'observe'

    const outcome = snapshot.outcomes?.find(
        (o) =>
            o.submission_id === control.request.submission_id &&
            o.operation === control.operation &&
            o.original_submission_id === control.original,
    )

    if (outcome) {
        if (outcome.status !== 'running') return 'settled'

        if (snapshot.attempt?.submission_id !== control.original)
            return 'settled'

        return snapshot.attempt.continuation_status === 'awaiting_dispatch'
            ? 'dispatch'
            : 'observe'
    }

    const attempt = snapshot.attempt

    if (attempt?.submission_id !== control.original) return 'obsolete'

    if (control.operation === 'cancel') {
        // A running answer does not prove the cancellation reached the server.
        // Retry only the frozen cancellation while its target still matches.
        return (attempt.status === 'running' ||
            attempt.status === 'awaiting_clarification') &&
            attempt.clarification?.id === control.request.clarification_id &&
            snapshot.revision === control.request.expected_revision
            ? 'retry'
            : 'obsolete'
    }

    if (attempt.status === 'running') return 'observe'

    if (
        attempt.status === 'awaiting_clarification' &&
        attempt.clarification?.id === control.request.clarification_id &&
        snapshot.revision === control.request.expected_revision
    )
        return 'retry'

    return 'obsolete'
}

export function ClarificationFlow({
    handle,
    snapshot,
    onSnapshot,
}: {
    handle: Handle
    snapshot: Snapshot
    onSnapshot: (snapshot: Snapshot) => void
}) {
    const [loaded] = useState(() => {
        try {
            return { saved: readSaved(handle), error: '' }
        } catch (failure) {
            return {
                saved: { controls: [] },
                error:
                    failure instanceof Error
                        ? failure.message
                        : 'Recovery failed.',
            }
        }
    })

    const [saved, setSaved] = useState(loaded.saved)
    const savedRef = useRef(saved)

    const [error, setError] = useState(
        loaded.error ||
            (loaded.saved.controls.some((c) => c.conflicted)
                ? 'Saved submission content conflicts with the server. Reset the chat to continue.'
                : ''),
    )

    const [working, setWorking] = useState(false)
    const [checking, setChecking] = useState(false)
    const [cancelling, setCancelling] = useState(false)
    const cancelBusy = useRef(false)
    const latestRevision = useRef(snapshot.revision)

    const [stopped, setStopped] = useState(
        loaded.saved.controls.some((c) => c.conflicted),
    )

    const statusRef = useRef<HTMLParagraphElement>(null)
    useEffect(() => {
        if (snapshot.attempt?.status === 'running') statusRef.current?.focus()
    }, [snapshot.attempt?.status])
    const busy = useRef(false)
    const mounted = useRef(true)
    const attempts = useRef(0)
    const notBefore = useRef(0)
    const mayRetry = useRef(true)
    useEffect(() => {
        mounted.current = true

        return () => {
            mounted.current = false
        }
    }, [])

    function save(next: Saved) {
        // Repeated cancellation attempts can outgrow the display history budget.
        // Drop oldest records first, but always retain the exact unresolved body.
        let excess = next.controls.length - maxSavedControls

        const controls = next.controls.filter((control) => {
            if (
                excess <= 0 ||
                control.request.submission_id === next.unresolved
            )
                return true
            excess -= 1

            return false
        })

        next = { ...next, controls }
        // Persist before transport. If storage is full, do not send an
        // unrecoverable request. Never edit an existing control's request.
        sessionStorage.setItem(storageKey(handle), JSON.stringify(next))
        savedRef.current = next
        setSaved(next)
    }

    function apply(next: Snapshot) {
        if (
            !mounted.current ||
            loaded.error ||
            next.revision < latestRevision.current
        )
            return
        latestRevision.current = next.revision
        const current = savedRef.current
        let unresolved = current.unresolved

        const controls = current.controls
            .map((c) => {
                const outcome = next.outcomes?.find(
                    (o) =>
                        o.submission_id === c.request.submission_id &&
                        o.operation === c.operation &&
                        o.original_submission_id === c.original,
                )

                const action = recoveryAction(next, c)

                if (
                    c.request.submission_id === unresolved &&
                    ['settled', 'obsolete'].includes(action)
                )
                    // Cancellation can lose a revision race to answer acceptance
                    // before dispatch acquires a slot. Restore that exact saved
                    // answer so recovery can dispatch it instead of only polling.
                    unresolved =
                        c.operation === 'cancel' && action === 'obsolete'
                            ? current.controls.findLast(
                                  (answer) =>
                                      answer.operation === 'answer' &&
                                      answer.original === c.original &&
                                      answer.request.clarification_id ===
                                          c.request.clarification_id &&
                                      recoveryAction(next, answer) ===
                                          'dispatch',
                              )?.request.submission_id
                            : undefined

                return outcome && !c.conflicted ? { ...c, accepted: true } : c
            })
            .filter(
                (c) =>
                    c.request.submission_id === unresolved ||
                    next.turns.some((t) => t.submission_id === c.original) ||
                    next.attempt?.submission_id === c.original,
            )

        save({ ...current, controls, unresolved })
        onSnapshot(next)
    }

    function failed(cause: unknown) {
        if (!mounted.current) return

        if (cause instanceof RequestError) {
            notBefore.current = Date.now() + (cause.retryAfter ?? 2) * 1000
            mayRetry.current = cause.retryable
        }

        setError(
            cause instanceof Error
                ? cause.message
                : 'Clarification could not be completed.',
        )
    }

    async function send(control: SavedControl) {
        if (busy.current || cancelBusy.current || loaded.error) return
        busy.current = true
        setWorking(true)
        setError('')
        let failure: unknown

        try {
            const next =
                control.operation === 'answer'
                    ? await submitClarification(handle, control.request)
                    : await cancelClarification(handle, control.request)

            apply(next)
        } catch (caught) {
            if (!mounted.current) return
            failure = caught

            if (
                caught instanceof RequestError &&
                caught.code === 'submission_conflict'
            ) {
                save({
                    ...savedRef.current,
                    controls: savedRef.current.controls.map((c) =>
                        c.request.submission_id ===
                        control.request.submission_id
                            ? { ...c, conflicted: true, accepted: false }
                            : c,
                    ),
                })
            }

            failed(caught)

            // Every uncertain or rejected response is reconciled before deciding
            // whether the immutable request can be retried or the draft edited.
            try {
                const next = await getConversation(handle)
                apply(next)

                if (
                    caught instanceof RequestError &&
                    [
                        'invalid_clarification_answers',
                        'revision_conflict',
                        'clarification_conflict',
                    ].includes(caught.code) &&
                    !next.outcomes?.some(
                        (o) =>
                            o.submission_id === control.request.submission_id,
                    )
                ) {
                    const current = savedRef.current
                    save({
                        ...current,
                        unresolved:
                            current.unresolved === control.request.submission_id
                                ? undefined
                                : current.unresolved,
                        controls: current.controls.filter(
                            (c) =>
                                c.request.submission_id !==
                                control.request.submission_id,
                        ),
                    })
                    setStopped(true)
                }

                if (
                    caught instanceof RequestError &&
                    caught.code === 'submission_conflict'
                )
                    setStopped(true)
            } catch (reconciliationError) {
                failed(reconciliationError)
                setStopped(true)
            }
        } finally {
            busy.current = false

            if (mounted.current) {
                setWorking(false)

                if (failure && !mayRetry.current) setStopped(true)
            }
        }
    }

    async function refresh(manual = false) {
        if (busy.current || loaded.error || Date.now() < notBefore.current)
            return

        if (manual && !savedRef.current.controls.some((c) => c.conflicted)) {
            attempts.current = 0
            mayRetry.current = true
            setStopped(false)
        }

        busy.current = true
        setChecking(true)

        try {
            const next = await getConversation(handle)
            apply(next)
            setError('')
        } catch (failure) {
            failed(failure)
            setStopped(true)
        } finally {
            busy.current = false

            if (mounted.current) setChecking(false)
        }
    }

    const onRefresh = useEffectEvent(refresh)
    const onSend = useEffectEvent(send)
    const onApply = useEffectEvent(apply)
    useEffect(() => {
        onApply(snapshot)
    }, [snapshot])

    const unresolved = saved.controls.find(
        (c) => c.request.submission_id === saved.unresolved,
    )

    const action = unresolved ? recoveryAction(snapshot, unresolved) : undefined
    const active = snapshot.attempt?.status === 'running'
    useEffect(() => {
        if (
            working ||
            cancelling ||
            checking ||
            stopped ||
            loaded.error ||
            (!unresolved && !active)
        )
            return

        if (attempts.current >= 12) return

        const timer = window.setTimeout(
            () => {
                attempts.current += 1

                if (
                    unresolved &&
                    (action === 'dispatch' || action === 'retry') &&
                    mayRetry.current
                )
                    void onSend(unresolved)
                else void onRefresh()
            },
            Math.max(5000, notBefore.current - Date.now()),
        )

        return () => window.clearTimeout(timer)
    }, [
        working,
        cancelling,
        checking,
        stopped,
        unresolved,
        action,
        active,
        snapshot,
        loaded.error,
    ])

    function submit(answers: Answer[]) {
        const pending = snapshot.attempt?.clarification

        if (
            !pending ||
            busy.current ||
            cancelBusy.current ||
            savedRef.current.unresolved
        )
            return

        const request: AnswerRequest = {
            conversation_id: handle.conversation_id,
            clarification_id: pending.id,
            submission_id: crypto.randomUUID(),
            expected_revision: snapshot.revision,
            answers: structuredClone(answers),
        }

        const control: SavedControl = {
            operation: 'answer',
            request,
            pending: structuredClone(pending),
            original: snapshot.attempt!.submission_id,
            accepted: false,
        }

        try {
            save({
                ...savedRef.current,
                controls: [...savedRef.current.controls, control],
                unresolved: request.submission_id,
            })
            attempts.current = 0
            mayRetry.current = true
            setStopped(false)
            void send(control)
        } catch (failure) {
            failed(failure)
        }
    }

    async function cancel() {
        if (cancelBusy.current || loaded.error) return
        cancelBusy.current = true
        setCancelling(true)
        let control: SavedControl | undefined

        try {
            const next = await getConversation(handle)

            if (!mounted.current) return
            apply(next)
            const pending = next.attempt?.clarification

            if (
                !pending ||
                !['running', 'awaiting_clarification'].includes(
                    next.attempt!.status,
                )
            )
                return

            const request: CancelRequest = {
                conversation_id: handle.conversation_id,
                clarification_id: pending.id,
                submission_id: crypto.randomUUID(),
                expected_revision: next.revision,
            }

            control = {
                operation: 'cancel',
                request,
                pending: structuredClone(pending),
                original: next.attempt!.submission_id,
                accepted: false,
            }
            save({
                ...savedRef.current,
                controls: [...savedRef.current.controls, control],
                unresolved: request.submission_id,
            })
            attempts.current = 0
            mayRetry.current = true
            setStopped(false)
            apply(await cancelClarification(handle, request))
        } catch (failure) {
            if (!mounted.current) return
            failed(failure)

            try {
                const next = await getConversation(handle)
                apply(next)

                if (
                    control &&
                    failure instanceof RequestError &&
                    ['revision_conflict', 'clarification_conflict'].includes(
                        failure.code,
                    ) &&
                    !next.outcomes?.some(
                        (o) =>
                            o.submission_id === control!.request.submission_id,
                    )
                ) {
                    const current = savedRef.current

                    if (current.unresolved === control.request.submission_id)
                        save({ ...current, unresolved: undefined })
                }
            } catch (reconciliationError) {
                failed(reconciliationError)
                setStopped(true)
            }
        } finally {
            cancelBusy.current = false

            if (mounted.current) setCancelling(false)
        }
    }

    const pending =
        snapshot.attempt?.status === 'awaiting_clarification'
            ? snapshot.attempt.clarification
            : null

    const expiresAt = pending?.expires_at
    useEffect(() => {
        if (!expiresAt || working || checking || loaded.error) return
        const remaining = Date.parse(expiresAt) - Date.now()

        if (remaining < -1000) return

        const timer = window.setTimeout(
            () => void onRefresh(),
            Math.min(2147483647, Math.max(50, remaining + 50)),
        )

        return () => window.clearTimeout(timer)
    }, [expiresAt, working, checking, loaded.error])

    const attempt = snapshot.attempt
    const terminal = attempt?.status

    const failedContinuation =
        attempt?.status === 'failed' &&
        snapshot.outcomes?.some(
            (outcome) =>
                outcome.attempt_id === attempt.attempt_id &&
                outcome.operation === 'answer' &&
                outcome.status === 'failed',
        )

    const accepted = saved.controls.filter(
        (
            c,
        ): c is SavedControl & {
            operation: 'answer'
            request: AnswerRequest
        } => c.accepted && c.operation === 'answer',
    )

    return (
        <div className="grid min-w-0 gap-3">
            {accepted.map((c) => (
                <SubmittedAnswers
                    key={c.request.submission_id}
                    pending={c.pending}
                    answers={c.request.answers}
                />
            ))}
            {pending && !unresolved?.accepted && !loaded.error && (
                <ClarificationCard
                    key={`${pending.id}:${snapshot.revision}`}
                    pending={pending}
                    initialAnswers={
                        saved.draft?.id === pending.id
                            ? saved.draft.answers
                            : unresolved?.operation === 'answer' &&
                                unresolved.request.clarification_id ===
                                    pending.id
                              ? unresolved.request.answers
                              : []
                    }
                    disabled={
                        working || checking || cancelling || Boolean(unresolved)
                    }
                    onSubmit={submit}
                    onDraft={(answers) => {
                        try {
                            save({
                                ...savedRef.current,
                                draft: { id: pending.id, answers },
                            })
                        } catch (failure) {
                            failed(failure)
                        }
                    }}
                />
            )}
            {(working || active || unresolved) && (
                <p ref={statusRef} tabIndex={-1} role="status">
                    {working
                        ? 'Submitting clarification…'
                        : action === 'dispatch'
                          ? 'Answers accepted. Waiting to continue your request.'
                          : active
                            ? 'Continuing your original request…'
                            : 'Checking the submitted clarification…'}
                </p>
            )}
            {terminal === 'cancelled' && (
                <p role="status">
                    Request cancelled. Your completed conversation is preserved.
                </p>
            )}
            {terminal === 'expired' && (
                <p role="status">
                    The clarification expired. Send your request again.
                </p>
            )}
            {failedContinuation && (
                <p role="status">
                    The continuation failed. Send your request again.
                </p>
            )}
            {error && (
                <p role="alert" className="wrap-anywhere text-destructive">
                    {error}
                </p>
            )}
            {(unresolved || active || error) && (
                <Button
                    variant="outline"
                    disabled={working || checking}
                    onClick={() => void refresh(true)}
                >
                    Check status and retry
                </Button>
            )}
            {(pending || (active && snapshot.attempt?.clarification)) && (
                <Button
                    variant="outline"
                    disabled={cancelling}
                    onClick={() => void cancel()}
                >
                    Cancel request
                </Button>
            )}
        </div>
    )
}
