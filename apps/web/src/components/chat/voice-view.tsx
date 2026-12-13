import {
    Component,
    lazy,
    Suspense,
    useLayoutEffect,
    useRef,
    useState,
} from 'react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import type { AgentState } from '@/components/elevenlabs-ui/orb'
import { VoiceIcon } from './voice-icon'

const Orb = lazy(() => import('@/components/elevenlabs-ui/orb'))

function StillOrb() {
    return (
        <div className="m-auto size-9/10 rounded-full bg-[radial-gradient(circle_at_35%_28%,#ffe2a0,#d58a19_55%,#4d270b)]" />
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

export function VoiceView({
    status,
    onEnd,
}: {
    status: string
    onEnd: () => void
}) {
    const dialog = useRef<HTMLDialogElement>(null)

    const [animate] = useState(
        () =>
            typeof WebGL2RenderingContext !== 'undefined' &&
            !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    )

    useLayoutEffect(() => {
        const view = dialog.current

        if (!view) return

        view.showModal()

        return () => view.close()
    }, [])

    let state: AgentState = null

    if (status === 'Listening') state = 'listening'

    if (status === 'Speaking') state = 'talking'

    if (status === 'Transcribing' || status === 'Waiting for answer')
        state = 'thinking'

    return (
        <dialog
            ref={dialog}
            aria-label="Voice mode"
            className="fixed inset-0 m-0 size-full max-h-none max-w-none overflow-hidden bg-background p-0 text-foreground"
            onCancel={(event) => {
                event.preventDefault()
                onEnd()
            }}
        >
            <div className="grid size-full grid-rows-[1fr_auto_1fr] justify-items-center px-5">
                <div
                    aria-hidden="true"
                    className="row-start-2 grid size-[min(75vw,53dvh,26rem)] place-items-center"
                >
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
                <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    aria-label="Stop voice"
                    title="End voice"
                    className="row-start-3 mt-6 size-12 self-start rounded-full"
                    onClick={onEnd}
                >
                    <VoiceIcon kind="close" />
                </Button>
                <p role="status" className="sr-only">
                    {status}
                </p>
            </div>
        </dialog>
    )
}
