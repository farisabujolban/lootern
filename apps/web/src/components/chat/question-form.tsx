import type { FormEventHandler } from 'react'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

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
        <form
            className="rounded-2xl border border-panel-border bg-panel p-5.5 max-[500px]:p-4.5"
            onSubmit={onSubmit}
        >
            <label
                className="mb-3.25 block text-[13px] text-label"
                htmlFor="message"
            >
                Your question
            </label>
            <Textarea
                className="field-sizing-fixed min-h-21 resize-y border-0 p-0.5 leading-[1.7] text-question shadow-none md:text-base"
                id="message"
                value={message}
                maxLength={4000}
                rows={3}
                onChange={(event) => onMessageChange(event.target.value)}
                disabled={pending}
                required
            />
            <div className="mt-4.5 flex items-center justify-between gap-3.75">
                <span className="text-xs text-provider">
                    LangChain + Gemini
                </span>
                <Button
                    className="h-auto cursor-pointer rounded-[9px] px-4.5 py-3 text-[13px] font-[650]"
                    disabled={pending || !message.trim()}
                    type="submit"
                >
                    {pending ? 'Reading schema…' : 'Ask Lootern'}
                </Button>
            </div>
        </form>
    )
}
