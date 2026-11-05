import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { MessageFooter } from '@/components/ui/message'

export function CopyMessage({
    text,
    label,
    timestamp,
}: {
    text: string
    label: string
    timestamp?: string
}) {
    const [state, setState] = useState<'idle' | 'copying' | 'copied' | 'error'>(
        'idle',
    )

    useEffect(() => {
        if (state !== 'copied') return
        const timeout = window.setTimeout(() => setState('idle'), 2000)

        return () => window.clearTimeout(timeout)
    }, [state])

    async function copy() {
        setState('copying')

        try {
            await navigator.clipboard.writeText(text)
            setState('copied')
        } catch {
            setState('error')
        }
    }

    return (
        <MessageFooter>
            <Button
                type="button"
                variant="ghost"
                size="sm"
                className="cursor-pointer"
                aria-label={state === 'copied' ? `${label}: Copied` : label}
                disabled={state === 'copying'}
                onClick={() => void copy()}
            >
                <svg
                    aria-hidden="true"
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                >
                    {state === 'copied' ? (
                        <path d="m5 12 4 4L19 6" />
                    ) : (
                        <>
                            <rect width="14" height="14" x="8" y="8" rx="2" />
                            <path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" />
                        </>
                    )}
                </svg>
                {state === 'copied' ? 'Copied' : 'Copy'}
            </Button>
            {timestamp && (
                <time
                    dateTime={timestamp}
                    title={new Date(timestamp).toLocaleString()}
                    className="ml-1 shrink-0 text-xs tabular-nums"
                >
                    {new Date(timestamp).toLocaleTimeString([], {
                        hour: 'numeric',
                        minute: '2-digit',
                    })}
                </time>
            )}
            <span
                role="status"
                className={
                    state === 'error' ? 'text-xs text-destructive' : 'sr-only'
                }
            >
                {state === 'copied' && 'Copied to clipboard.'}
                {state === 'error' && 'Could not copy. Try again.'}
            </span>
        </MessageFooter>
    )
}
