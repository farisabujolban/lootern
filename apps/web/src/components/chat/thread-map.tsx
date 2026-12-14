import { useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { ConversationMap } from '@/components/ui/conversation-map'
import type { ConversationMapEntry } from '@/components/ui/conversation-map'

// The chat fade reaches 40px at most. Leave two more pixels above the question.
const jumpInset = 42

export function ThreadMap({
    entries,
    viewportRef,
}: {
    entries: readonly ConversationMapEntry[]
    viewportRef: RefObject<HTMLDivElement | null>
}) {
    const [position, setPosition] = useState<{
        activeId?: string
        visibleIds: string[]
    }>({ visibleIds: [] })

    const selected = useRef<{ id: string; scrollTop: number } | null>(null)

    const firstId = entries[0]?.id
    const lastId = entries.at(-1)?.id
    const count = entries.length

    useEffect(() => {
        const viewport = viewportRef.current

        if (!viewport || count < 2) return

        function update() {
            if (!viewport) return
            const bounds = viewport.getBoundingClientRect()
            let activeId = firstId
            const visibleIds: string[] = []

            for (const marker of viewport.querySelectorAll<HTMLElement>(
                '[data-map-turn]',
            )) {
                const id = marker.dataset.mapTurn

                if (!id) continue
                const rect = marker.getBoundingClientRect()

                if (rect.top <= bounds.top + jumpInset + 1) activeId = id

                if (rect.bottom > bounds.top && rect.top < bounds.bottom)
                    visibleIds.push(id)
            }

            const selection = selected.current

            // A short thread or the end of the viewport can prevent exact alignment.
            if (
                selection &&
                Math.abs(viewport.scrollTop - selection.scrollTop) <= 1 &&
                visibleIds.includes(selection.id)
            ) {
                activeId = selection.id
            } else {
                selected.current = null
            }

            setPosition({ activeId, visibleIds })
        }

        const resize =
            typeof ResizeObserver === 'undefined'
                ? undefined
                : new ResizeObserver(update)

        resize?.observe(viewport)

        if (viewport.firstElementChild)
            resize?.observe(viewport.firstElementChild)
        viewport.addEventListener('scroll', update, { passive: true })
        const frame = requestAnimationFrame(update)

        return () => {
            cancelAnimationFrame(frame)
            resize?.disconnect()
            viewport.removeEventListener('scroll', update)
        }
    }, [viewportRef, count, firstId, lastId])

    if (count < 2) return null

    return (
        <ConversationMap
            {...position}
            entries={entries}
            className="ml-0.5 shrink-0"
            onSelect={(id) => {
                const viewport = viewportRef.current

                const marker = viewport?.querySelector<HTMLElement>(
                    `[data-map-turn="${CSS.escape(id)}"]`,
                )

                if (!viewport || !marker) return
                viewport.scrollTo({
                    behavior: 'instant',
                    top:
                        viewport.scrollTop +
                        marker.getBoundingClientRect().top -
                        viewport.getBoundingClientRect().top -
                        jumpInset,
                })
                selected.current = { id, scrollTop: viewport.scrollTop }
                setPosition((current) => ({ ...current, activeId: id }))
            }}
        />
    )
}
