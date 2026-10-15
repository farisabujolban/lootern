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
        <main className="mx-auto max-w-212.5 px-7 pt-9.5 pb-7.5 max-[500px]:px-5 max-[500px]:py-6.25">
            <header className="flex items-center justify-between">
                <a
                    className="text-[29px] font-[750] tracking-[-1.3px] text-brand no-underline"
                    href="/"
                >
                    lootern<span className="text-brand-accent">.</span>
                </a>
                <span className="rounded-full border border-badge-border px-3 py-1.75 text-xs text-badge">
                    Synthetic data
                </span>
            </header>
            <section className="mt-18.5 mb-8.25 max-[500px]:mt-12.5">
                <p className="my-[1em] text-[11px] font-[650] tracking-[2px] text-eyebrow">
                    INTEGRATION PROOF OF CONCEPT
                </p>
                <h1 className="my-4.75 text-[clamp(35px,6vw,57px)] leading-[1.1] font-semibold tracking-[-2px]">
                    A first look inside
                    <br />
                    your database.
                </h1>
                <p className="my-[1em] max-w-133.75 text-base leading-[1.65] text-description">
                    Ask about the available tables and columns. One agent, one
                    schema tool, and a real PostgreSQL connection.
                </p>
            </section>
            <QuestionForm
                message={message}
                pending={pending}
                onMessageChange={setMessage}
                onSubmit={submit}
            />
            <section className="my-6.75" aria-live="polite" aria-busy={pending}>
                {pending && (
                    <p className="my-[1em] text-[13px] leading-[1.6] text-muted-foreground">
                        The agent is checking the database structure.
                    </p>
                )}
                {error && (
                    <Alert variant="destructive">
                        <AlertTitle>Could not read the schema</AlertTitle>
                        <AlertDescription className="block wrap-anywhere">
                            {error} You can send your question again.
                        </AlertDescription>
                    </Alert>
                )}
                {result && <SchemaAnswer result={result} />}
            </section>
            <footer className="pt-5.5 text-xs leading-[1.6] text-footer">
                No March catalog is loaded. This page inspects a disposable
                fixture schema.
            </footer>
        </main>
    )
}
