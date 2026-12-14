import { Component, lazy, Suspense, useState } from 'react'
import type { ReactNode } from 'react'
import type { AgentState } from '@/components/elevenlabs-ui/orb'

const Orb = lazy(() => import('@/components/elevenlabs-ui/orb'))

function StillOrb() {
    return (
        <div className="absolute inset-0 m-auto size-9/10 rounded-full bg-[radial-gradient(circle_at_35%_28%,#ffe2a0,#d58a19_55%,#4d270b)]" />
    )
}

class OrbFallback extends Component<
    { children: ReactNode },
    { failed: boolean }
> {
    state = { failed: false }

    static getDerivedStateFromError() {
        return { failed: true }
    }

    render() {
        return this.state.failed ? <StillOrb /> : this.props.children
    }
}

export function VoiceView({ status }: { status: string }) {
    const [animate] = useState(
        () =>
            typeof WebGL2RenderingContext !== 'undefined' &&
            !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    )

    let state: AgentState = null

    if (status === 'Listening') state = 'listening'

    if (status === 'Speaking') state = 'talking'

    if (status === 'Transcribing' || status === 'Waiting for answer')
        state = 'thinking'

    return (
        <section
            aria-label="Voice mode"
            className="pointer-events-none absolute inset-s-1/2 bottom-0 z-10 size-(--voice-orb-size) -translate-x-1/2"
        >
            <div aria-hidden="true" className="relative size-full">
                {animate ? (
                    <OrbFallback>
                        <Suspense fallback={<StillOrb />}>
                            <Orb state={state} />
                        </Suspense>
                    </OrbFallback>
                ) : (
                    <StillOrb />
                )}
            </div>
            <p role="status" className="sr-only">
                {status}
            </p>
        </section>
    )
}
