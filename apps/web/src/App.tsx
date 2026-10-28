import { useState } from 'react'
import { sendMessage } from './api'
import type { ChatResponse } from './api'
import { QuestionForm } from '@/components/chat/question-form'
import { Answer } from '@/components/chat/answer'
import { CopyMessage } from '@/components/chat/copy-message'
import { DataNotes } from '@/components/chat/data-notes'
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

export default function App() {
    const [message, setMessage] = useState('')
    const [turns, setTurns] = useState<Turn[]>([])
    const [activeQuestion, setActiveQuestion] = useState<Question | null>(null)
    const [error, setError] = useState('')
    const [pending, setPending] = useState(false)

    async function submit(text: string) {
        if (pending || !text.trim() || text.length > 4000) return
        const question = {
            id: crypto.randomUUID(),
            text: text.trim(),
            sentAt: new Date().toISOString(),
        }
        setMessage(text)
        setActiveQuestion(question)
        setPending(true)
        setError('')
        try {
            const result = await sendMessage(question.text)
            // Displayed turns are local UI state; the API still receives empty history.
            const answeredAt = new Date().toISOString()
            setTurns((previous) => [
                ...previous,
                { ...question, result, answeredAt },
            ])
            setActiveQuestion(null)
            setMessage('')
        } catch (failure) {
            setError(
                failure instanceof Error
                    ? failure.message
                    : 'The request failed.',
            )
        } finally {
            setPending(false)
        }
    }

    return (
        <main className="mx-auto flex h-dvh max-w-212.5 flex-col px-7 pt-9.5 pb-7.5 max-[500px]:px-5 max-[500px]:py-6.25">
            <header className="shrink-0">
                <a
                    className="text-[29px] font-[750] tracking-[-1.3px] text-brand no-underline"
                    href="/"
                >
                    lootern<span className="text-brand-accent">.</span>
                </a>
            </header>
            <h1 className="sr-only">Lootern chat</h1>
            <MessageScrollerProvider autoScroll>
                <MessageScroller className="my-6 flex-1">
                    <MessageScrollerViewport
                        aria-label="Conversation"
                        className="scroll-fade rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                        <MessageScrollerContent
                            className="gap-6 px-1 py-2"
                            aria-label="Chat messages"
                            aria-live="polite"
                            aria-relevant="additions text"
                        >
                            {turns.flatMap((turn) => [
                                <MessageScrollerItem
                                    key={`${turn.id}-question`}
                                    messageId={`${turn.id}-question`}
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
                                    <Alert variant="destructive">
                                        <AlertTitle>
                                            Could not complete your question
                                        </AlertTitle>
                                        <AlertDescription className="block wrap-anywhere">
                                            {error} You can send your question
                                            again.
                                        </AlertDescription>
                                    </Alert>
                                </MessageScrollerItem>
                            )}
                        </MessageScrollerContent>
                    </MessageScrollerViewport>
                    <MessageScrollerButton />
                </MessageScroller>
            </MessageScrollerProvider>
            <DataNotes
                limitations={turns.flatMap((turn) => turn.result.limitations)}
            />
            {turns.length === 0 && activeQuestion === null && (
                <div
                    role="group"
                    aria-label="Suggested questions"
                    className="mb-3 flex shrink-0 scrollbar-none gap-2 overflow-x-auto overscroll-x-contain py-1"
                >
                    <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="shrink-0 cursor-pointer"
                        onClick={() =>
                            void submit(
                                'What tables and columns are available?',
                            )
                        }
                    >
                        What tables and columns are available?
                    </Button>
                </div>
            )}
            <QuestionForm
                message={message}
                pending={pending}
                onMessageChange={setMessage}
                onSubmit={(event) => {
                    event.preventDefault()
                    void submit(message)
                }}
            />
        </main>
    )
}
