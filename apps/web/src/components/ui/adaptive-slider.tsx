// Adapted from Viora UI's CompactAdaptiveSlider by Kartik Mhatre.
// https://www.vioraui.dedyn.io/components/adaptive-slider
// MIT license in public/assets/viora-adaptive-slider-LICENSE.txt.

import type { ReactNode } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import type { ThinkingLevel } from '@/api'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import {
    defaultThinkingLevel,
    thinkingLevelColors,
    thinkingLevelLabels,
    thinkingLevels,
} from '@/lib/thinking-level'
import { cn } from '@/lib/utils'

const trackSpring = { type: 'spring', stiffness: 350, damping: 32 } as const

export function CompactAdaptiveSlider({
    level,
    onLevelChange,
    logo,
    children,
}: {
    level: ThinkingLevel
    onLevelChange: (level: ThinkingLevel) => void
    logo: ReactNode
    children: ReactNode
}) {
    const reduceMotion = useReducedMotion()
    const index = thinkingLevels.indexOf(level)
    const progress = index / (thinkingLevels.length - 1)
    const thumbOffset = `calc(${progress} * (100% - 28px))`
    const fillWidth = `calc(${thumbOffset} + 28px)`
    const currentLabel = thinkingLevelLabels[level]
    const defaultLabel = thinkingLevelLabels[defaultThinkingLevel]
    const color = thinkingLevelColors[level]
    const transition = reduceMotion ? { duration: 0 } : trackSpring

    return (
        <motion.div
            className="w-67.5 max-w-(--available-width) rounded-[22px] border border-[#333] bg-panel p-3.5 text-zinc-100 shadow-2xl select-none"
            initial={reduceMotion ? false : { opacity: 0, y: 12, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{
                type: 'spring',
                stiffness: 450,
                damping: 30,
                mass: 0.8,
            }}
        >
            <div className="mb-2 grid grid-cols-[1.5rem_1fr_1.5rem] items-center px-1 text-center">
                <div className="flex items-center justify-center">{logo}</div>
                <div>
                    <p
                        className={cn(
                            'flex items-center justify-center gap-0.5 text-[13px] font-bold tracking-tight transition-colors',
                            color.text,
                        )}
                    >
                        {currentLabel}
                        <MaterialSymbol
                            name="chevron_right"
                            className="size-3"
                        />
                    </p>
                    {children}
                </div>
                <button
                    type="button"
                    onClick={() => onLevelChange(defaultThinkingLevel)}
                    title={`Reset to default (${defaultLabel})`}
                    aria-label={`Reset to default (${defaultLabel})`}
                    className="grid size-6 cursor-pointer place-items-center rounded-full bg-white/5 text-zinc-300 transition-colors outline-none hover:bg-white/10 hover:text-white focus-visible:ring-2 focus-visible:ring-white/80"
                >
                    <MaterialSymbol
                        name="refresh"
                        className="size-3.5 -scale-x-100"
                    />
                </button>
            </div>

            <div className="relative flex h-7 w-full items-center overflow-hidden rounded-full bg-[#363636]">
                <div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-0 z-20 flex items-center justify-between px-3"
                >
                    {thinkingLevels.map((tick) => (
                        <span
                            key={tick}
                            className="size-1 rounded-full bg-white/45"
                        />
                    ))}
                </div>

                <motion.div
                    aria-hidden="true"
                    className={cn(
                        'pointer-events-none absolute inset-y-0 left-0 z-10 overflow-hidden rounded-full bg-linear-to-r transition-colors',
                        color.fill,
                    )}
                    initial={false}
                    animate={{ width: fillWidth }}
                    transition={transition}
                >
                    {!reduceMotion && (
                        <motion.div
                            className="pointer-events-none absolute inset-0 bg-linear-to-r from-transparent via-white/35 to-transparent"
                            initial={{ x: '-100%', skewX: -20 }}
                            animate={{ x: ['-100%', '200%'] }}
                            transition={{
                                repeat: Infinity,
                                duration: 2.2,
                                ease: 'linear',
                            }}
                        />
                    )}
                </motion.div>

                <input
                    aria-label="Thinking level"
                    aria-valuetext={currentLabel}
                    type="range"
                    min={0}
                    max={thinkingLevels.length - 1}
                    step={1}
                    value={index}
                    onChange={(event) => {
                        const next =
                            thinkingLevels[event.currentTarget.valueAsNumber]

                        if (next) onLevelChange(next)
                    }}
                    className="peer absolute inset-0 z-40 m-0 h-7 w-full cursor-pointer appearance-none opacity-0 [&::-moz-range-thumb]:size-7 [&::-moz-range-thumb]:border-0 [&::-webkit-slider-thumb]:size-7 [&::-webkit-slider-thumb]:appearance-none"
                />

                <motion.div
                    aria-hidden="true"
                    className="pointer-events-none absolute top-0 z-30 flex size-7 items-center justify-center rounded-full peer-focus-visible:[&>span]:ring-2 peer-focus-visible:[&>span]:ring-ring peer-focus-visible:[&>span]:ring-inset"
                    initial={false}
                    animate={{ left: thumbOffset }}
                    transition={transition}
                >
                    <span className="size-6 rounded-full bg-white shadow-[0_2px_6px_rgba(0,0,0,0.35),inset_0_1px_1px_rgba(255,255,255,0.8)]" />
                </motion.div>
            </div>
        </motion.div>
    )
}
