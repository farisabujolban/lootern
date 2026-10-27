import { useState } from 'react'
import type { FormEvent } from 'react'
import { sendMessage } from './api'
import type { ChatResponse } from './api'
import { QuestionForm } from '@/components/chat/question-form'
import { SchemaAnswer } from '@/components/chat/schema-answer'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

export default function App() {
    const [message, setMessage] = useState(
        'What tables and columns are available?',
    )
    const [result, setResult] = useState<ChatResponse | null>(null)
    const [error, setError] = useState('')
    const [pending, setPending] = useState(false)

    async function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault()
        if (pending || !message.trim()) return
        setPending(true)
        setError('')
        setResult(null)
        try {
            setResult(await sendMessage(message.trim()))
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
        <main className="mx-auto flex min-h-dvh max-w-212.5 flex-col px-7 pt-9.5 pb-7.5 max-[500px]:px-5 max-[500px]:py-6.25">
            <header className="flex items-center justify-between">
                <a
                    className="text-[29px] font-[750] tracking-[-1.3px] text-brand no-underline"
                    href="/"
                >
                    lootern<span className="text-brand-accent">.</span>
                </a>
            </header>
            <h1 className="sr-only">Lootern chat</h1>
            <section
                className="my-6.75 flex-1"
                aria-live="polite"
                aria-busy={pending}
            >
                {pending && (
                    <p className="my-[1em] text-[13px] leading-[1.6] text-muted-foreground">
                        The agent is checking your question.
                    </p>
                )}
                {error && (
                    <Alert variant="destructive">
                        <AlertTitle>
                            Could not complete your question
                        </AlertTitle>
                        <AlertDescription className="block wrap-anywhere">
                            {error} You can send your question again.
                        </AlertDescription>
                    </Alert>
                )}
                {result && <SchemaAnswer result={result} />}
            </section>
            <QuestionForm
                message={message}
                pending={pending}
                onMessageChange={setMessage}
                onSubmit={(event) => void submit(event)}
            />
        </main>
    )
}
