import type { ChatResponse } from '@/api'
import {
    Trace,
    TraceCollapsible,
    TraceCollapsibleContent,
    TraceCollapsibleTrigger,
    TraceLine,
    TraceTitle,
} from '@/components/ui/trace'

const labels = {
    get_database_schema: 'Inspect database schema',
    search_games: 'Search games',
    search_documents: 'Search documents',
    execute_sql: 'Execute SQL',
    display_table: 'Display table',
    unknown_tool: 'Unknown tool',
}

export function ToolActivity({
    calls,
}: {
    calls: NonNullable<ChatResponse['tool_calls']>
}) {
    if (calls.length === 0) return null

    return (
        <Trace role="group" aria-label="Tools used">
            {calls.map((call, index) => (
                <TraceCollapsible key={index}>
                    <TraceCollapsibleTrigger>
                        <TraceLine
                            status={
                                call.status === 'error' ? 'error' : undefined
                            }
                        >
                            <TraceTitle>
                                {labels[call.name]} ·{' '}
                                {call.status === 'error'
                                    ? 'Failed'
                                    : 'Completed'}
                            </TraceTitle>
                        </TraceLine>
                    </TraceCollapsibleTrigger>
                    <TraceCollapsibleContent>
                        <p className="text-sm wrap-anywhere">{call.summary}</p>
                        {call.details && (
                            <pre
                                // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                                tabIndex={0}
                                role="group"
                                aria-label="Tool details"
                                className="mt-2 max-h-64 overflow-y-auto rounded-md bg-muted p-3 text-xs wrap-anywhere whitespace-pre-wrap"
                            >
                                <code>{call.details}</code>
                            </pre>
                        )}
                    </TraceCollapsibleContent>
                </TraceCollapsible>
            ))}
        </Trace>
    )
}
