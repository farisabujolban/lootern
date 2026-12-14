import { Popover } from '@base-ui/react/popover'
import type { ThinkingLevel } from '@/api'
import { CompactAdaptiveSlider } from '@/components/ui/adaptive-slider'
import { InputGroupButton } from '@/components/ui/input-group'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import { thinkingLevelColors, thinkingLevelLabels } from '@/lib/thinking-level'
import { cn } from '@/lib/utils'
// Gemini spark by Google LLC, https://commons.wikimedia.org/wiki/File:Google_Gemini_icon_2025.svg
import geminiSpark from '@/assets/gemini-spark.svg?no-inline'

const modelName = 'Gemini 3.5 Flash-Lite'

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

    return (
        <Popover.Root>
            <Popover.Trigger
                render={<InputGroupButton size="sm" variant="chat-ghost" />}
                className="group h-chat-control min-w-0 shrink cursor-pointer rounded-2xl bg-panel text-[11px] font-semibold shadow-lg ring-1 ring-panel-border/60 transition-colors ring-inset hover:bg-panel data-popup-open:ring-panel-border max-[500px]:gap-1 max-[500px]:px-1 max-[360px]:px-0 max-[360px]:ring-0 dark:hover:bg-panel"
                aria-label={`Model: ${modelName} · ${label}`}
                disabled={disabled}
            >
                <img src={geminiSpark} alt="" className="size-3.5 shrink-0" />
                <span className="truncate text-white">{modelName}</span>
                <span
                    aria-hidden="true"
                    className="font-mono text-zinc-500 max-[360px]:hidden"
                >
                    ·
                </span>
                <span
                    className={cn(
                        'w-11 shrink-0 text-center max-[360px]:hidden',
                        thinkingLevelColors[level].text,
                    )}
                >
                    {label}
                </span>
                <MaterialSymbol
                    name="chevron_right"
                    className="size-3 rotate-90 text-zinc-400 transition-transform group-data-popup-open:-rotate-90 motion-reduce:transition-none max-[500px]:hidden"
                />
            </Popover.Trigger>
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
