import type { ThinkingLevel } from '@/api'

export const thinkingLevels = [
    'minimal',
    'low',
    'medium',
    'high',
] as const satisfies readonly ThinkingLevel[]

export const defaultThinkingLevel: ThinkingLevel = 'low'

export const thinkingLevelLabels: Record<ThinkingLevel, string> = {
    minimal: 'Minimal',
    low: 'Low',
    medium: 'Medium',
    high: 'High',
}

export const thinkingLevelColors: Record<
    ThinkingLevel,
    { text: string; fill: string }
> = {
    minimal: {
        text: 'text-emerald-400',
        fill: 'from-emerald-500 to-emerald-600',
    },
    low: { text: 'text-emerald-400', fill: 'from-emerald-500 to-emerald-600' },
    medium: { text: 'text-sky-400', fill: 'from-sky-400 to-blue-600' },
    high: { text: 'text-indigo-400', fill: 'from-violet-400 to-indigo-600' },
}
