import { z } from 'zod'
import type { EditorView } from '@codemirror/view'
import {
    useEffect,
    useEffectEvent,
    useLayoutEffect,
    useRef,
    useState,
} from 'react'
import {
    sendMessage,
    createConversation,
    getConversation,
    deleteConversation,
    RequestError,
} from './api'
import type {
    ChatResponse,
    Handle,
    Snapshot,
    PendingSubmission,
    ThinkingLevel,
} from './api'
import { defaultThinkingLevel, thinkingLevels } from '@/lib/thinking-level'
import type { Room } from 'livekit-client'
import { ClarificationFlow } from '@/components/chat/clarification-flow'
import { ThreadMap } from '@/components/chat/thread-map'
import { QuestionForm } from '@/components/chat/question-form'
import { useVoice } from './voice'
import { VoiceView } from '@/components/chat/voice-view'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import { Answer } from '@/components/chat/answer'
import { CopyMessage } from '@/components/chat/copy-message'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Bubble, BubbleContent } from '@/components/ui/bubble'
import { Message, MessageContent } from '@/components/ui/message'
import {
    MessageScrollerProvider,
    MessageScroller,
    MessageScrollerViewport,
    MessageScrollerContent,
    MessageScrollerItem,
    MessageScrollerButton,
} from '@/components/ui/message-scroller'

type Question = { id: string; text: string; sentAt: string }

type Turn = Question & { result: ChatResponse; answeredAt: string }

const suggestedQuestions = [
    'What tables and columns are available?',
    'How are games and genres related?',
]

function UserMessage({ text, sentAt }: { text: string; sentAt: string }) {
    return (
        <Message align="end">
            <MessageContent>
                <Bubble align="end">
                    <BubbleContent className="wrap-anywhere whitespace-pre-wrap">
                        {text}
                    </BubbleContent>
                </Bubble>
                <CopyMessage
                    text={text}
                    label="Copy question"
                    timestamp={sentAt}
                />
            </MessageContent>
        </Message>
    )
}

export default function App({
    createVoiceRoom,
    showResetChatButton = false,
}: {
    createVoiceRoom?: () => Room
    showResetChatButton?: boolean
}) {
    const [message, setMessage] = useState('')

    const [thinkingLevel, setThinkingLevel] =
        useState<ThinkingLevel>(defaultThinkingLevel)

    const conversationViewport = useRef<HTMLDivElement>(null)
    const editorRef = useRef<EditorView>(null)
    const [turns, setTurns] = useState<Turn[]>([])
    const [activeQuestion, setActiveQuestion] = useState<Question | null>(null)
    const [error, setError] = useState('')
    const [pending, setPending] = useState(false)
    const voice = useVoice(createVoiceRoom)
    const voiceSubmission = useRef<string | null>(null)
    const voiceTurn = useRef<string | null>(null)
    const voiceSync = useRef<symbol | null>(null)
    const resolveVoiceReconciliation = useRef<(() => void) | null>(null)
    const [voiceRefreshNeeded, setVoiceRefreshNeeded] = useState(false)

    const [mode, setMode] = useState<
        'loading' | 'memory' | 'independent' | 'unavailable'
    >('loading')

    const [handle, setHandle] = useState<Handle | undefined>()
    const [revision, setRevision] = useState(0)
    const [snapshot, setSnapshot] = useState<Snapshot | undefined>()
    const [truncated, setTruncated] = useState(false)
    const submission = useRef<PendingSubmission | undefined>(undefined)
    const [thinkingLevelLocked, setThinkingLevelLocked] = useState(false)

    function setPendingSubmission(next: PendingSubmission | undefined) {
        submission.current = next
        setThinkingLevelLocked(!!next)
    }

    // Releasing a transport identity must not give an older attempt ownership
    // of the current draft. Terminal snapshots may also be applied repeatedly.
    const draftOwner = useRef<string | undefined>(undefined)
    const reconciledTerminal = useRef<string | undefined>(undefined)
    const sending = useRef(false)
    const resetting = useRef(false)
    const initializing = useRef(false)
    const focusOnReady = useRef(false)

    const currentVoice = useRef({ revision: 0, blocked: true })

    const awaitingClarification =
        snapshot?.attempt?.status === 'awaiting_clarification'

    const running = snapshot?.attempt?.status === 'running'
    useLayoutEffect(() => {
        currentVoice.current = {
            revision,
            blocked:
                pending ||
                running ||
                awaitingClarification ||
                voiceRefreshNeeded,
        }
    })

    useEffect(() => {
        if (pending || voiceTurn.current) return
        const resolve = resolveVoiceReconciliation.current
        resolveVoiceReconciliation.current = null
        resolve?.()
    })

    function restore(snapshot: Snapshot, preserveDraft = false) {
        setSnapshot(snapshot)
        const attempt = snapshot.attempt
        preserveDraft ||=
            !!attempt && attempt.submission_id === voiceSubmission.current

        const ownsDraft =
            !draftOwner.current || draftOwner.current === attempt?.submission_id

        const active =
            attempt &&
            ['running', 'awaiting_clarification'].includes(attempt.status)

        const reconcileTerminal =
            attempt &&
            !active &&
            ownsDraft &&
            reconciledTerminal.current !== attempt.submission_id

        if (active && !preserveDraft) {
            draftOwner.current = attempt.submission_id
            setMessage('')
        }

        if (reconcileTerminal && !preserveDraft) {
            draftOwner.current = attempt.submission_id
            reconciledTerminal.current = attempt.submission_id
            focusOnReady.current = true
        }

        if (attempt?.status === 'completed' && reconcileTerminal) {
            setActiveQuestion(null)

            if (!preserveDraft) setMessage('')
            setPendingSubmission(undefined)
            sessionStorage.removeItem(
                `lootern-chat-submission:${snapshot.conversation_id}`,
            )
        }

        if (
            attempt &&
            (active || reconcileTerminal || preserveDraft) &&
            !snapshot.turns.some(
                (turn) => turn.submission_id === attempt.submission_id,
            )
        ) {
            setActiveQuestion((previous) =>
                previous?.id === attempt.submission_id
                    ? previous
                    : {
                          id: attempt.submission_id,
                          text: attempt.message,
                          sentAt: new Date().toISOString(),
                      },
            )

            if (
                !preserveDraft &&
                attempt.status !== 'running' &&
                attempt.status !== 'awaiting_clarification'
            ) {
                setPendingSubmission(undefined)
                sessionStorage.removeItem(
                    `lootern-chat-submission:${snapshot.conversation_id}`,
                )
                setMessage(attempt.status === 'failed' ? attempt.message : '')
            }
        }

        if (preserveDraft && attempt?.status === 'completed')
            setActiveQuestion(null)
        setRevision(snapshot.revision)
        setTruncated(snapshot.context_truncated)
        setTurns(
            snapshot.turns.map((turn) => ({
                id: turn.submission_id,
                text: turn.message,
                sentAt: turn.question_at,
                answeredAt: turn.answer_at,
                result: turn,
            })),
        )

        if (
            snapshot.turns.some(
                (turn) =>
                    turn.submission_id === submission.current?.submission_id,
            )
        ) {
            reconciledTerminal.current = submission.current?.submission_id
            setPendingSubmission(undefined)
            sessionStorage.removeItem(
                `lootern-chat-submission:${snapshot.conversation_id}`,
            )
            setActiveQuestion(null)
            setMessage('')
        }
    }

    function loaded(value: { handle: Handle; snapshot: Snapshot }) {
        const saved = sessionStorage.getItem(
            `lootern-chat-submission:${value.handle.conversation_id}`,
        )

        if (saved) {
            const parsed = savedQuestionSchema.safeParse(JSON.parse(saved))

            if (!parsed.success)
                throw new Error(
                    'Invalid saved question. Reset the chat to continue.',
                )
            const pending = parsed.data
            setPendingSubmission(pending)
            draftOwner.current = pending.submission_id
            setMessage(pending.message)
            setThinkingLevel(pending.thinking_level ?? defaultThinkingLevel)
            setActiveQuestion({
                id: pending.submission_id,
                text: pending.message,
                sentAt: new Date().toISOString(),
            })
        }

        setHandle(value.handle)
        restore(value.snapshot)
        setMode('memory')
        setError('')
    }

    function initializationFailed(cause: unknown) {
        if (
            cause instanceof RequestError &&
            cause.code === 'conversation_memory_disabled'
        ) {
            sessionStorage.removeItem('lootern-conversation')
            setHandle(undefined)
            setMode('independent')
            setError('')
        } else {
            setMode('unavailable')
            setError(
                cause instanceof Error
                    ? cause.message
                    : 'Conversation unavailable.',
            )
        }
    }

    async function initialize() {
        if (initializing.current) return
        initializing.current = true

        try {
            loaded(await loadConversation())
        } catch (failure) {
            initializationFailed(failure)
        } finally {
            initializing.current = false
        }
    }

    const initialLoad = useRef<ReturnType<typeof loadConversation> | undefined>(
        undefined,
    )

    const onLoaded = useEffectEvent(loaded)
    const onInitializationFailed = useEffectEvent(initializationFailed)
    useEffect(() => {
        let active = true
        initialLoad.current ??= loadConversation()
        void initialLoad.current.then(
            (value) => {
                if (active) {
                    try {
                        onLoaded(value)
                    } catch (failure) {
                        onInitializationFailed(failure)
                    }
                }
            },
            (failure) => {
                if (active) onInitializationFailed(failure)
            },
        )

        return () => {
            active = false
        }
    }, [])

    useEffect(() => {
        if (
            !pending &&
            (mode === 'memory' || mode === 'independent') &&
            focusOnReady.current
        ) {
            focusOnReady.current = false
            document.getElementById('message')?.focus()
        }
    }, [pending, mode, snapshot?.attempt?.status])

    async function reset(preserveDraft = false) {
        if (
            sending.current ||
            resetting.current ||
            voiceTurn.current ||
            voice.releaseState
        )
            return
        resetting.current = true
        setPending(true)

        try {
            const stopped = voice.stop()

            if (stopped && !(await stopped)) return
            voiceSubmission.current = null
            setVoiceRefreshNeeded(false)
            const previousHandle = handle ?? readSavedHandle()

            if (previousHandle) {
                try {
                    await deleteConversation(previousHandle)
                } catch (failure) {
                    if (
                        !(failure instanceof RequestError) ||
                        failure.code !== 'conversation_unavailable'
                    )
                        throw failure
                }
            }

            sessionStorage.removeItem('lootern-conversation')
            focusOnReady.current = true
            setHandle(undefined)
            setTurns([])
            setSnapshot(undefined)

            if (previousHandle)
                sessionStorage.removeItem(
                    `lootern-chat-submission:${previousHandle.conversation_id}`,
                )

            if (previousHandle)
                sessionStorage.removeItem(
                    `lootern-clarification:${previousHandle.conversation_id}`,
                )
            setActiveQuestion(null)
            setPendingSubmission(undefined)
            draftOwner.current = undefined
            reconciledTerminal.current = undefined

            if (!preserveDraft) setMessage('')
            await initialize()
        } catch (failure) {
            setError(
                failure instanceof Error ? failure.message : 'Reset failed.',
            )
        } finally {
            resetting.current = false
            setPending(false)
        }
    }

    async function syncVoice(
        conversation: Handle,
        id: string | null,
        errorMessage?: string,
    ) {
        const sync = Symbol()
        voiceSync.current = sync

        try {
            let next = await getConversation(conversation)

            if (voiceSync.current !== sync) return

            // On disconnect, the API still owns cancellation and can briefly report running.
            if (
                id &&
                next.attempt?.submission_id === id &&
                next.attempt.status === 'running'
            ) {
                await new Promise((resolve) => setTimeout(resolve, 700))

                if (voiceSync.current !== sync) return
                next = await getConversation(conversation)

                if (voiceSync.current !== sync) return
            }

            setActiveQuestion(null)
            restore(next, true)
            setVoiceRefreshNeeded(next.attempt?.status === 'running')

            if (next.attempt?.status === 'awaiting_clarification')
                void voice.stop()

            if (
                errorMessage &&
                !next.turns.some((turn) => turn.submission_id === id)
            )
                setError(errorMessage)
        } catch {
            if (voiceSync.current !== sync) return
            setVoiceRefreshNeeded(true)
            setError(
                'Could not refresh the voice question. Reconnect to the chat to see its status.',
            )
        } finally {
            if (voiceSync.current === sync) {
                voiceSync.current = null
                voiceTurn.current = null
                setPending(false)
            }
        }
    }

    function toggleVoice() {
        if (voice.status || voice.releaseState === 'failed') {
            void voice.stop()

            return
        }

        if (
            !handle ||
            message.length > 0 ||
            !!editorRef.current?.state.doc.length ||
            sending.current ||
            resetting.current ||
            submission.current ||
            voice.releaseState ||
            currentVoice.current.blocked
        )
            return
        void voice.handsFree(handle, {
            transcript: (id, text) => {
                if (
                    voiceTurn.current ||
                    sending.current ||
                    resetting.current ||
                    submission.current ||
                    currentVoice.current.blocked
                )
                    return null
                voiceSubmission.current = id
                voiceTurn.current = id
                setActiveQuestion({
                    id,
                    text,
                    sentAt: new Date().toISOString(),
                })
                setError('')
                setPending(true)

                return currentVoice.current.revision
            },
            settled: (message) =>
                new Promise<void>((resolve) => {
                    // Release any queued transcript after the snapshot commits.
                    resolveVoiceReconciliation.current = resolve
                    void syncVoice(handle, voiceTurn.current, message)
                }),
            expired: (message) => {
                // An in-flight refresh for this handle can still settle after release.
                voiceSync.current = null
                voiceSubmission.current = null
                voiceTurn.current = null
                setVoiceRefreshNeeded(false)
                setActiveQuestion(null)
                setSnapshot(undefined)
                setPending(false)
                initializationFailed(new Error(message))
            },
        })
    }

    async function submit(text: string) {
        if (
            sending.current ||
            resetting.current ||
            voiceTurn.current ||
            voice.releaseState ||
            voiceRefreshNeeded ||
            pending ||
            (mode !== 'memory' && mode !== 'independent') ||
            snapshot?.attempt?.status === 'awaiting_clarification' ||
            snapshot?.attempt?.status === 'running' ||
            !text.trim() ||
            text.length > 4000
        )
            return
        sending.current = true
        const stopped = voice.stop()

        if (stopped && !(await stopped)) {
            sending.current = false

            return
        }

        const unresolved = submission.current

        if (unresolved && unresolved.message !== text.trim()) {
            setError(
                'Retry the unresolved question or reset the chat before sending a different question.',
            )
            sending.current = false

            return
        }

        const identity = unresolved ?? {
            submission_id: crypto.randomUUID(),
            expected_revision: revision,
            message: text.trim(),
            thinking_level: thinkingLevel,
        }

        if (mode === 'memory' && handle) {
            try {
                sessionStorage.setItem(
                    `lootern-chat-submission:${handle.conversation_id}`,
                    JSON.stringify(identity),
                )
                setPendingSubmission(identity)
            } catch {
                setError(
                    'Could not save this question for recovery. Free session storage and retry.',
                )
                sending.current = false

                return
            }
        }

        const question = {
            id: identity.submission_id,
            text: text.trim(),
            sentAt: new Date().toISOString(),
        }

        draftOwner.current = identity.submission_id
        setMessage(text)
        setActiveQuestion(question)
        setPending(true)
        setError('')

        try {
            const result = await sendMessage(
                question.text,
                handle,
                submission.current,
                identity.thinking_level ?? defaultThinkingLevel,
            )

            if ('snapshot' in result) {
                restore(result.snapshot)

                return
            }

            setTurns((previous) => {
                const completed = [
                    ...previous.filter((turn) => turn.id !== question.id),
                    {
                        ...question,
                        sentAt: result.question_at ?? question.sentAt,
                        result,
                        answeredAt:
                            result.answer_at ?? new Date().toISOString(),
                    },
                ]

                return handle
                    ? completed.filter(
                          (turn) =>
                              (turn.result.revision ?? 0) >=
                              (result.retained_from_revision ?? 0),
                      )
                    : completed.slice(-10)
            })

            if (handle) {
                setRevision(result.revision!)
                setTruncated(result.context_truncated!)
            }

            reconciledTerminal.current = identity.submission_id
            setPendingSubmission(undefined)

            if (handle)
                sessionStorage.removeItem(
                    `lootern-chat-submission:${handle.conversation_id}`,
                )
            setActiveQuestion(null)
            setMessage('')

            if (handle) {
                try {
                    restore(await getConversation(handle))
                } catch {
                    setError(
                        'Your answer was saved, but the chat refresh failed. You can continue asking questions.',
                    )
                }
            }
        } catch (failure) {
            if (handle) {
                try {
                    const next = await getConversation(handle)
                    restore(next)

                    if (
                        next.turns.some(
                            (turn) =>
                                turn.submission_id === identity.submission_id,
                        ) ||
                        (next.attempt?.submission_id ===
                            identity.submission_id &&
                            ['running', 'awaiting_clarification'].includes(
                                next.attempt.status,
                            ))
                    ) {
                        setError('')

                        return
                    }
                } catch {
                    /* Retain the exact original request for manual recovery. */
                }
            }

            if (failure instanceof RequestError) {
                if (
                    failure.code === 'conversation_unavailable' ||
                    failure.code === 'conversation_memory_disabled'
                ) {
                    sessionStorage.removeItem('lootern-conversation')
                    setHandle(undefined)
                    setMode('unavailable')
                } else if (
                    !['conversation_busy', 'revision_conflict'].includes(
                        failure.code,
                    )
                ) {
                    setPendingSubmission(undefined)

                    if (handle)
                        sessionStorage.removeItem(
                            `lootern-chat-submission:${handle.conversation_id}`,
                        )
                }

                if (failure.code === 'revision_conflict' && handle) {
                    try {
                        const latest = await getConversation(handle)
                        restore(latest)
                        setPendingSubmission(undefined)
                        sessionStorage.removeItem(
                            `lootern-chat-submission:${handle.conversation_id}`,
                        )

                        if (
                            !latest.attempt ||
                            !['running', 'awaiting_clarification'].includes(
                                latest.attempt.status,
                            )
                        )
                            setActiveQuestion(null)
                    } catch {
                        /* Preserve the unresolved state. */
                    }
                }
            }

            setError(
                failure instanceof Error
                    ? failure.message
                    : 'The request failed.',
            )
        } finally {
            setPending(false)
            sending.current = false
        }
    }

    const emptyThread = turns.length === 0 && activeQuestion === null

    const resetButtonVisible =
        showResetChatButton && (mode === 'memory' || mode === 'unavailable')

    return (
        <main className="mx-auto flex h-dvh max-w-206.5 flex-col px-4 pb-7.5">
            {(mode === 'unavailable' || resetButtonVisible) && (
                <header className="mt-9.5 mb-6 flex shrink-0 justify-end gap-2 pr-3.25">
                    {mode === 'unavailable' && (
                        <>
                            <Button
                                type="button"
                                variant="chat-ghost"
                                size="icon"
                                className="size-chat-control"
                                aria-label="Retry connection"
                                title="Retry connection"
                                disabled={pending || !!voice.releaseState}
                                onClick={() => {
                                    setError('')
                                    void initialize()
                                }}
                            >
                                <MaterialSymbol name="refresh" />
                            </Button>
                            <Button
                                type="button"
                                variant="chat-ghost"
                                size="icon"
                                className="size-chat-control"
                                aria-label="Start a new chat"
                                title="Start a new chat"
                                disabled={pending || !!voice.releaseState}
                                onClick={() => void reset(true)}
                            >
                                <MaterialSymbol name="add_comment" />
                            </Button>
                        </>
                    )}
                    {resetButtonVisible && (
                        <Button
                            type="button"
                            variant="chat-ghost"
                            size="icon"
                            className="size-chat-control bg-panel dark:bg-input/30"
                            aria-label="Reset chat"
                            title="Reset chat"
                            disabled={
                                mode === 'unavailable' ||
                                pending ||
                                !!voice.releaseState
                            }
                            onClick={() => void reset()}
                        >
                            <MaterialSymbol name="ink_eraser" />
                        </Button>
                    )}
                </header>
            )}
            <h1 className="sr-only">Lootern chat</h1>
            {truncated && (
                <p>
                    Older turns were removed. Lootern remembers only the
                    displayed conversation.
                </p>
            )}
            <MessageScrollerProvider autoScroll>
                <MessageScroller className="mb-6 flex-1 flex-row [--voice-orb-size:min(5rem,16dvh)]">
                    <ThreadMap
                        viewportRef={conversationViewport}
                        entries={turns.map((turn) => ({
                            id: turn.id,
                            title: turn.text,
                            preview: turn.result.answer,
                        }))}
                    />
                    <MessageScrollerViewport
                        ref={conversationViewport}
                        aria-label="Conversation"
                        className="scroll-fade-t rounded-md pe-4 outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                        <MessageScrollerContent
                            className={
                                voice.status
                                    ? 'gap-6 px-1 pt-2 pb-[calc(var(--voice-orb-size)+0.75rem)]'
                                    : 'gap-6 px-1 py-2'
                            }
                            aria-label="Chat messages"
                            aria-live="polite"
                            aria-relevant="additions text"
                        >
                            {turns.flatMap((turn) => [
                                <MessageScrollerItem
                                    key={`${turn.id}-question`}
                                    messageId={`${turn.id}-question`}
                                    data-map-turn={turn.id}
                                    scrollAnchor
                                >
                                    <UserMessage
                                        text={turn.text}
                                        sentAt={turn.sentAt}
                                    />
                                </MessageScrollerItem>,
                                <MessageScrollerItem
                                    key={`${turn.id}-answer`}
                                    messageId={`${turn.id}-answer`}
                                >
                                    <Message>
                                        <MessageContent>
                                            <Answer
                                                result={turn.result}
                                                timestamp={turn.answeredAt}
                                                readAloud={
                                                    voice.enabled ? (
                                                        <Button
                                                            type="button"
                                                            variant="chat-ghost"
                                                            size="icon"
                                                            className="size-chat-control rounded-lg text-muted-foreground"
                                                            aria-label={
                                                                voice.reading ===
                                                                turn.id
                                                                    ? 'Stop reading reply'
                                                                    : 'Read reply aloud'
                                                            }
                                                            title={
                                                                voice.reading ===
                                                                turn.id
                                                                    ? 'Stop reading reply'
                                                                    : 'Read reply aloud'
                                                            }
                                                            disabled={
                                                                pending ||
                                                                !!voice.releaseState
                                                            }
                                                            onClick={() =>
                                                                void voice.read(
                                                                    turn.id,
                                                                    turn.result
                                                                        .answer,
                                                                )
                                                            }
                                                        >
                                                            <MaterialSymbol
                                                                name={
                                                                    voice.reading ===
                                                                    turn.id
                                                                        ? 'stop'
                                                                        : 'volume_up'
                                                                }
                                                            />
                                                        </Button>
                                                    ) : undefined
                                                }
                                            />
                                        </MessageContent>
                                    </Message>
                                </MessageScrollerItem>,
                            ])}
                            {activeQuestion && (
                                <MessageScrollerItem
                                    messageId={`${activeQuestion.id}-question`}
                                    scrollAnchor
                                >
                                    <UserMessage
                                        text={activeQuestion.text}
                                        sentAt={activeQuestion.sentAt}
                                    />
                                </MessageScrollerItem>
                            )}
                            {handle && snapshot && (
                                <MessageScrollerItem messageId="clarification">
                                    <ClarificationFlow
                                        key={handle.conversation_id}
                                        handle={handle}
                                        snapshot={snapshot}
                                        onSnapshot={restore}
                                    />
                                </MessageScrollerItem>
                            )}
                            {pending && (
                                <MessageScrollerItem messageId="pending">
                                    <p
                                        role="status"
                                        className="w-fit shimmer text-sm text-muted-foreground shimmer-color-foreground"
                                    >
                                        The agent is checking your question.
                                    </p>
                                </MessageScrollerItem>
                            )}
                            {error && (
                                <MessageScrollerItem messageId="error">
                                    {mode === 'unavailable' ? (
                                        <Message>
                                            <MessageContent>
                                                <Bubble
                                                    variant="ghost"
                                                    className="w-full"
                                                >
                                                    <BubbleContent
                                                        role="alert"
                                                        className="w-full leading-[1.8] wrap-anywhere"
                                                    >
                                                        <p className="font-medium">
                                                            Chat unavailable
                                                        </p>
                                                        <p>{error}</p>
                                                    </BubbleContent>
                                                </Bubble>
                                            </MessageContent>
                                        </Message>
                                    ) : (
                                        <Alert variant="destructive">
                                            <AlertTitle>
                                                Could not complete your question
                                            </AlertTitle>
                                            <AlertDescription className="block wrap-anywhere">
                                                {error}{' '}
                                                {mode === 'independent' &&
                                                    'You can send your question again.'}
                                            </AlertDescription>
                                        </Alert>
                                    )}
                                </MessageScrollerItem>
                            )}
                        </MessageScrollerContent>
                    </MessageScrollerViewport>
                    {emptyThread &&
                        !pending &&
                        !error &&
                        !voice.status &&
                        (mode === 'memory' || mode === 'independent') && (
                            <div className="pointer-events-none absolute inset-0 grid place-items-center px-4 text-center">
                                <div className="flex flex-col items-center gap-3">
                                    <a
                                        className="pointer-events-auto inline-flex h-chat-control items-center text-(length:--chat-control-size) leading-none font-[750] tracking-[-1.3px] text-brand no-underline"
                                        href="/"
                                    >
                                        <span className="-translate-y-px">
                                            lootern
                                            <span className="text-brand-accent">
                                                .
                                            </span>
                                        </span>
                                    </a>
                                    <h2 className="text-xl font-semibold tracking-tight text-balance text-heading sm:text-2xl">
                                        Ask anything about Steam games
                                    </h2>
                                </div>
                            </div>
                        )}
                    {voice.status && <VoiceView status={voice.status} />}
                    <MessageScrollerButton
                        variant="chat-ghost"
                        className={
                            voice.status
                                ? 'data-[direction=end]:bottom-[calc(var(--voice-orb-size)+0.75rem)]'
                                : undefined
                        }
                    />
                </MessageScroller>
            </MessageScrollerProvider>
            {emptyThread && (
                <div
                    role="group"
                    aria-label="Suggested questions"
                    className="mb-3 flex shrink-0 flex-wrap gap-2 py-1"
                >
                    {suggestedQuestions.map((question) => (
                        <Button
                            key={question}
                            type="button"
                            variant="outline"
                            size="sm"
                            className="shrink-0 cursor-pointer rounded-full"
                            disabled={
                                pending ||
                                !!voice.releaseState ||
                                voiceRefreshNeeded ||
                                mode === 'loading' ||
                                mode === 'unavailable'
                            }
                            onClick={() => void submit(question)}
                        >
                            {question}
                        </Button>
                    ))}
                </div>
            )}
            {(voice.dictation || voice.releaseState === 'stopping') && (
                <p role="status" className="mb-2 text-sm text-muted-foreground">
                    {voice.releaseState === 'stopping'
                        ? 'Stopping voice…'
                        : voice.dictation}
                </p>
            )}
            {voice.releaseState === 'failed' && (
                <p role="alert" className="mb-2 text-sm">
                    Could not stop the voice session. Retry stopping voice to
                    continue.
                </p>
            )}
            {voice.error && (
                <p role="alert" className="mb-2 text-sm">
                    {voice.error}
                </p>
            )}
            {voiceRefreshNeeded && handle && (
                <Button
                    type="button"
                    variant="outline"
                    disabled={pending || !!voice.releaseState}
                    onClick={() => {
                        setPending(true)
                        setError('')
                        void syncVoice(handle, voiceSubmission.current)
                    }}
                >
                    Refresh conversation
                </Button>
            )}
            <QuestionForm
                editorRef={editorRef}
                handsFree={
                    voice.enabled && mode === 'memory' && handle
                        ? {
                              active: !!voice.status,
                              releaseState: voice.releaseState,
                              onClick: toggleVoice,
                          }
                        : undefined
                }
                dictation={voice.dictation}
                dictationStream={voice.dictationStream}
                onDictate={
                    voice.enabled
                        ? (insert) => void voice.dictate(insert)
                        : undefined
                }
                onCancelDictation={() => void voice.stop()}
                message={message}
                pending={pending}
                thinkingLevel={thinkingLevel}
                thinkingLevelLocked={thinkingLevelLocked}
                onThinkingLevelChange={setThinkingLevel}
                disabled={
                    mode === 'loading' ||
                    mode === 'unavailable' ||
                    !!voice.releaseState ||
                    voiceRefreshNeeded ||
                    snapshot?.attempt?.status === 'running' ||
                    snapshot?.attempt?.status === 'awaiting_clarification'
                }
                onMessageChange={setMessage}
                onSubmit={(event) => {
                    event.preventDefault()
                    void submit(message)
                }}
            />
        </main>
    )
}

async function loadConversation(): Promise<{
    handle: Handle
    snapshot: Snapshot
}> {
    const handle = readSavedHandle()

    if (handle) return { handle, snapshot: await getConversation(handle) }

    if (sessionStorage.getItem('lootern-conversation'))
        throw new Error('Invalid saved conversation.')
    const created = await createConversation()
    sessionStorage.setItem(
        'lootern-conversation',
        JSON.stringify(created.handle),
    )

    return created
}

function readSavedHandle(): Handle | undefined {
    try {
        const saved = sessionStorage.getItem('lootern-conversation')

        if (!saved) return undefined
        const parsed = savedHandleSchema.safeParse(JSON.parse(saved))

        if (parsed.success) return parsed.data
    } catch {
        return undefined
    }

    return undefined
}

const savedQuestionSchema = z
    .object({
        submission_id: z.string(),
        message: z.string(),
        expected_revision: z.number().refine(Number.isSafeInteger),
        thinking_level: z.enum(thinkingLevels).optional(),
    })
    .passthrough()

const savedHandleSchema = z.object({
    conversation_id: z.string(),
    capability: z.string(),
})
