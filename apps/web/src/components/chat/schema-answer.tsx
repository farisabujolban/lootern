import type { ChatResponse } from '@/api'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { ScrollArea } from '@/components/ui/scroll-area'

export function SchemaAnswer({ result }: { result: ChatResponse }) {
    return (
        <>
            <h2
                className="my-[0.83em] text-sm font-semibold text-heading"
                id="schema-answer-title"
            >
                Schema answer
            </h2>
            <ScrollArea
                className="rounded-md **:data-[slot=scroll-area-viewport]:max-h-[min(50vh,24rem)] [&_[data-slot=scroll-area-viewport]>div]:block"
                aria-labelledby="schema-answer-title"
                role="region"
            >
                <div className="pr-4 text-sm leading-[1.8] wrap-anywhere whitespace-pre-wrap">
                    {result.answer}
                </div>
            </ScrollArea>
            {result.limitations.map((item) => (
                <Alert className="mt-5" role="note" key={item}>
                    <AlertDescription className="block wrap-anywhere">
                        {item}
                    </AlertDescription>
                </Alert>
            ))}
        </>
    )
}
