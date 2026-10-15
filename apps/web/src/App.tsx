import { useState } from 'react'
import type { FormEvent } from 'react'
import { sendMessage } from './api'
import type { ChatResponse } from './api'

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
            <form
                className="rounded-2xl border border-panel-border bg-panel p-5.5 max-[500px]:p-4.5"
                onSubmit={submit}
            >
                <label
                    className="mb-3.25 block text-[13px] text-label"
                    htmlFor="message"
                >
                    Your question
                </label>
                <textarea
                    className="block min-h-21 w-full resize-y border-0 bg-transparent p-0.5 leading-[1.7] text-question focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-[5px] focus-visible:outline-ring"
                    id="message"
                    value={message}
                    maxLength={4000}
                    rows={3}
                    onChange={(event) => setMessage(event.target.value)}
                    disabled={pending}
                    required
                />
                <div className="mt-4.5 flex items-center justify-between gap-3.75">
                    <span className="text-xs text-provider">
                        LangChain + Gemini
                    </span>
                    <button
                        className="cursor-pointer rounded-[9px] border-0 bg-primary px-4.5 py-3 text-[13px] font-[650] text-primary-foreground focus-visible:outline-[3px] focus-visible:outline-offset-4 focus-visible:outline-white disabled:cursor-default disabled:opacity-55"
                        disabled={pending || !message.trim()}
                        type="submit"
                    >
                        {pending ? 'Reading schema…' : 'Ask Lootern'}
                    </button>
                </div>
            </form>
            <section className="my-6.75" aria-live="polite" aria-busy={pending}>
                {pending && (
                    <p className="my-[1em] text-[13px] leading-[1.6] text-muted-foreground">
                        The agent is checking the database structure.
                    </p>
                )}
                {error && (
                    <p
                        role="alert"
                        className="my-[1em] leading-[1.6] text-error"
                    >
                        {error} You can send your question again.
                    </p>
                )}
                {result && (
                    <>
                        <h2 className="my-[0.83em] text-sm font-semibold text-heading">
                            Schema answer
                        </h2>
                        <div className="text-sm leading-[1.8] wrap-anywhere whitespace-pre-wrap">
                            {result.answer}
                        </div>
                        {result.limitations.map((item) => (
                            <p
                                className="mt-5 mb-[1em] border-t border-divider pt-4 text-[13px] leading-[1.6] text-muted-foreground"
                                key={item}
                            >
                                {item}
                            </p>
                        ))}
                    </>
                )}
            </section>
            <footer className="pt-5.5 text-xs leading-[1.6] text-footer">
                No March catalog is loaded. This page inspects a disposable
                fixture schema.
            </footer>
        </main>
    )
}
