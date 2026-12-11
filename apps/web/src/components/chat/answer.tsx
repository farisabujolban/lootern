import type { ReactNode } from 'react'
import Markdown from 'react-markdown'
import { DataTable } from '@/components/chat/data-table'
import remarkGfm from 'remark-gfm'
import type { ChatResponse } from '@/api'
import { ToolActivity } from '@/components/chat/tool-activity'
import { CopyMessage } from '@/components/chat/copy-message'
import { isGeneralDataLimitation } from '@/components/chat/data-notes'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Bubble, BubbleContent } from '@/components/ui/bubble'

export function Answer({
    result,
    timestamp,
    readAloud,
}: {
    result: ChatResponse
    timestamp?: string
    readAloud?: ReactNode
}) {
    return (
        <>
            <ToolActivity calls={result.tool_calls ?? []} />
            <Bubble variant="ghost" className="w-full">
                <BubbleContent
                    data-markdown=""
                    className="w-full leading-[1.8] wrap-anywhere"
                    role="article"
                    aria-label="Answer"
                >
                    <Markdown
                        remarkPlugins={[remarkGfm]}
                        disallowedElements={['img']}
                        components={{
                            pre: ({ children }) => (
                                // Wide code needs keyboard focus for horizontal scrolling.
                                <pre
                                    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                                    tabIndex={0}
                                    role="region"
                                    aria-label="Code block"
                                >
                                    {children}
                                </pre>
                            ),
                            table: ({ children }) => (
                                // Wide tables need keyboard focus for horizontal scrolling.
                                <div
                                    data-markdown-table=""
                                    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                                    tabIndex={0}
                                    role="region"
                                    aria-label="Data table"
                                >
                                    <table>{children}</table>
                                </div>
                            ),
                        }}
                    >
                        {result.answer}
                    </Markdown>
                </BubbleContent>
            </Bubble>
            {(result.tables ?? []).map((table) => (
                <DataTable key={table.id} attachment={table} />
            ))}
            {result.limitations
                .filter((item) => !isGeneralDataLimitation(item))
                .map((item) => (
                    <Alert role="note" key={item}>
                        <AlertDescription className="block wrap-anywhere">
                            {item}
                        </AlertDescription>
                    </Alert>
                ))}
            <div className="flex items-center gap-1">
                <CopyMessage
                    text={result.answer}
                    label="Copy answer"
                    timestamp={timestamp}
                />
                {readAloud}
            </div>
        </>
    )
}
