import { useState } from 'react'
import type { FormEventHandler } from 'react'
import { ModelSelector } from '@/components/chat/model-selector'
import { TextInput } from '@/components/ui/text-input'
import {
    InputGroup,
    InputGroupAddon,
    InputGroupButton,
} from '@/components/ui/input-group'

type QuestionFormProps = {
    message: string
    context?: string
    pending: boolean
    disabled?: boolean
    onMessageChange: (message: string) => void
    onSubmit: FormEventHandler<HTMLFormElement>
}

export function QuestionForm({
    message,
    context = 'Each question is independent.',
    pending,
    disabled = false,
    onMessageChange,
    onSubmit,
}: QuestionFormProps) {
    const blocked = pending || disabled

    const [grammarControls, setGrammarControls] =
        useState<HTMLDivElement | null>(null)

    return (
        <form
            className="shrink-0"
            onSubmit={(event) => {
                if (blocked || !message.trim() || message.length > 4000) {
                    event.preventDefault()

                    return
                }

                onSubmit(event)
            }}
        >
            <span className="sr-only" id="message-label">
                Your question
            </span>
            <InputGroup className="rounded-2xl border-panel-border bg-panel">
                <TextInput
                    className="text-base text-question"
                    id="message"
                    aria-labelledby="message-label"
                    aria-describedby="question-context"
                    value={message}
                    placeholder="Ask about Steam games..."
                    maxLength={4000}
                    onChange={onMessageChange}
                    grammar={{ enabled: true }}
                    grammarControlsContainer={grammarControls}
                    disabled={blocked}
                    required
                />
                <InputGroupAddon
                    align="block-end"
                    className="justify-between gap-3"
                >
                    <div className="flex min-w-0 flex-col items-start gap-1">
                        <div ref={setGrammarControls} />
                        <ModelSelector disabled={blocked} />
                    </div>
                    <InputGroupButton
                        className="h-9 shrink-0 cursor-pointer rounded-lg px-3"
                        variant="default"
                        size="sm"
                        disabled={
                            blocked || !message.trim() || message.length > 4000
                        }
                        type="submit"
                    >
                        {pending ? 'Working…' : 'Ask Lootern'}
                    </InputGroupButton>
                </InputGroupAddon>
            </InputGroup>
            <p
                id="question-context"
                className="mt-2 px-1 text-xs text-muted-foreground"
            >
                {context}
            </p>
        </form>
    )
}
