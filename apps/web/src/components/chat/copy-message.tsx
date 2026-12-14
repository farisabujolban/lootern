import { useEffect, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import { MessageFooter } from '@/components/ui/message'

export function CopyMessage({
    text,
    label,
    timestamp,
    actions,
}: {
    text: string
    label: string
    timestamp?: string
    actions?: ReactNode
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
                variant="chat-ghost"
                size="icon"
                className="size-chat-control cursor-pointer rounded-lg text-muted-foreground"
                aria-label={state === 'copied' ? `${label}: Copied` : label}
                disabled={state === 'copying'}
                onClick={() => void copy()}
            >
                <MaterialSymbol
                    name={state === 'copied' ? 'check' : 'content_copy'}
                />
            </Button>
            {actions}
            {timestamp && (
                <time
                    dateTime={timestamp}
                    title={new Date(timestamp).toLocaleString()}
                    className="shrink-0 text-xs tabular-nums group-data-[align=end]/message:order-first"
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
