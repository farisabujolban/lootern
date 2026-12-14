import { Popover } from '@base-ui/react/popover'
import { useEffect, useRef, useState } from 'react'
import type { ThinkingLevel } from '@/api'
import { CompactAdaptiveSlider } from '@/components/ui/adaptive-slider'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import { cn } from '@/lib/utils'
import { thinkingLevelColors, thinkingLevelLabels } from '@/lib/thinking-level'
// Gemini spark by Google LLC, https://commons.wikimedia.org/wiki/File:Google_Gemini_icon_2025.svg
import geminiSpark from '@/assets/gemini-spark.svg?no-inline'

const modelName = 'Gemini 3.5 Flash-Lite'
const minimumClearance = 12

export function ModelSelector({
    disabled,
    level,
    onLevelChange,
}: {
    disabled: boolean
    level: ThinkingLevel
    onLevelChange: (level: ThinkingLevel) => void
}) {
    const label = thinkingLevelLabels[level]
    const slotRef = useRef<HTMLDivElement>(null)
    const fullLabelRef = useRef<HTMLSpanElement>(null)

    const [compact, setCompact] = useState(
        () => typeof ResizeObserver !== 'undefined',
    )

    useEffect(() => {
        const slot = slotRef.current
        const fullLabel = fullLabelRef.current

        if (!slot || !fullLabel || typeof ResizeObserver === 'undefined') return

        const resize = new ResizeObserver(() => {
            const available = slot.getBoundingClientRect().width
            const required = fullLabel.getBoundingClientRect().width
            setCompact(available < required + minimumClearance)
        })

        resize.observe(slot)
        resize.observe(fullLabel)

        return () => resize.disconnect()
    }, [])

    return (
        <Popover.Root>
            <div
                ref={slotRef}
                className="flex min-w-chat-control flex-1 justify-end"
            >
                <Popover.Trigger
                    className={cn(
                        'relative inline-flex h-chat-control shrink-0 cursor-pointer items-center justify-center rounded-full bg-transparent text-[11px] font-semibold whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring hover:enabled:bg-border disabled:cursor-default disabled:opacity-50',
                        compact && 'w-chat-control overflow-hidden',
                    )}
                    aria-label={`Model: ${modelName} · ${label}`}
                    disabled={disabled}
                >
                    <span
                        ref={fullLabelRef}
                        className={cn(
                            'inline-flex w-max items-center gap-1.5 pr-1.5 pl-2',
                            compact && 'invisible absolute',
                        )}
                    >
                        <img
                            src={geminiSpark}
                            alt=""
                            className="size-3.5 shrink-0"
                        />
                        <span className="text-white">{modelName}</span>
                        <span
                            aria-hidden="true"
                            className="shrink-0 text-zinc-500"
                        >
                            ·
                        </span>
                        <span className={thinkingLevelColors[level].text}>
                            {label}
                        </span>
                    </span>
                    {compact && (
                        <MaterialSymbol
                            name="neurology"
                            className="text-white"
                        />
                    )}
                </Popover.Trigger>
            </div>
            <Popover.Portal>
                <Popover.Positioner
                    side="top"
                    align="end"
                    sideOffset={10}
                    collisionPadding={12}
                    className="z-50"
                >
                    <Popover.Popup
                        aria-label="Model"
                        className="origin-(--transform-origin) transition-opacity duration-150 outline-none data-ending-style:opacity-0 motion-reduce:transition-none"
                    >
                        <CompactAdaptiveSlider
                            level={level}
                            onLevelChange={onLevelChange}
                            logo={
                                <img
                                    src={geminiSpark}
                                    alt=""
                                    className="size-4"
                                />
                            }
                        >
                            <Popover.Description className="text-[11px] leading-tight font-medium tracking-tight text-white">
                                {modelName}
                            </Popover.Description>
                        </CompactAdaptiveSlider>
                    </Popover.Popup>
                </Popover.Positioner>
            </Popover.Portal>
        </Popover.Root>
    )
}
