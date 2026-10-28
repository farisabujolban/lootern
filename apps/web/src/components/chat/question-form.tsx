import type { FormEventHandler } from 'react'
import { ModelSelector } from '@/components/chat/model-selector'
import {
    InputGroup,
    InputGroupAddon,
    InputGroupButton,
    InputGroupTextarea,
} from '@/components/ui/input-group'

type QuestionFormProps = {
    message: string
    pending: boolean
    onMessageChange: (message: string) => void
    onSubmit: FormEventHandler<HTMLFormElement>
}

export function QuestionForm({
    message,
    pending,
    onMessageChange,
    onSubmit,
}: QuestionFormProps) {
    return (
        <form className="shrink-0" onSubmit={onSubmit}>
            <label className="sr-only" htmlFor="message">
                Your question
            </label>
            <InputGroup className="rounded-2xl border-panel-border bg-panel">
                <InputGroupTextarea
                    className="max-h-36 min-h-20 px-4 leading-relaxed text-question md:text-base"
                    id="message"
                    aria-describedby="question-context"
                    value={message}
                    placeholder="Ask about Steam games..."
                    maxLength={4000}
                    rows={3}
                    onChange={(event) => onMessageChange(event.target.value)}
                    disabled={pending}
                    required
                />
                <InputGroupAddon
                    align="block-end"
                    className="justify-between gap-3"
                >
                    <ModelSelector disabled={pending} />
                    <InputGroupButton
                        className="h-9 shrink-0 cursor-pointer rounded-lg px-3"
                        variant="default"
                        size="sm"
                        disabled={pending || !message.trim()}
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
                Each question is independent.
            </p>
        </form>
    )
}
