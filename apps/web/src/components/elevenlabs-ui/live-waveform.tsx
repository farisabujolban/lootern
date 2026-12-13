// Scrolling LiveWaveform adapted from ElevenLabs UI, MIT.
// https://github.com/elevenlabs/ui/blob/ab51fc716103525ec3746b4ec70cd868aae3a34c/apps/www/registry/elevenlabs-ui/ui/live-waveform.tsx
// See public/assets/elevenlabs-ui-license.txt.
import { useEffect, useRef } from 'react'

export function LiveWaveform({ stream }: { stream: MediaStream }) {
    const canvasRef = useRef<HTMLCanvasElement>(null)

    useEffect(() => {
        const canvas = canvasRef.current
        const ctx = canvas?.getContext('2d')

        if (!canvas || !ctx || typeof AudioContext === 'undefined') return

        let audio: AudioContext | undefined
        let frame = 0

        try {
            audio = new AudioContext()
            const analyser = audio.createAnalyser()
            analyser.fftSize = 256
            analyser.smoothingTimeConstant = 0.8
            audio.createMediaStreamSource(stream).connect(analyser)
            void audio.resume().catch(() => {})

            const samples = new Uint8Array(analyser.frequencyBinCount)
            const history: number[] = []
            const firstBin = Math.floor(samples.length * 0.05)
            const lastBin = Math.floor(samples.length * 0.4)
            const barColor = getComputedStyle(canvas).color
            let lastUpdate = -Infinity

            function draw(time: number) {
                frame = requestAnimationFrame(draw)

                if (!canvas || !ctx || time - lastUpdate < 30) return
                lastUpdate = time

                const { clientWidth: width, clientHeight: height } = canvas
                const ratio = window.devicePixelRatio || 1
                const pixelWidth = Math.round(width * ratio)
                const pixelHeight = Math.round(height * ratio)

                if (
                    canvas.width !== pixelWidth ||
                    canvas.height !== pixelHeight
                ) {
                    canvas.width = pixelWidth
                    canvas.height = pixelHeight
                }

                analyser.getByteFrequencyData(samples)
                let sum = 0

                for (let bin = firstBin; bin < lastBin; bin++)
                    sum += samples[bin]

                const level = Math.min(
                    1,
                    Math.max(0.05, (sum / (lastBin - firstBin) / 255) * 2),
                )

                history.push(level)

                if (history.length > 200) history.shift()

                ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
                ctx.clearRect(0, 0, width, height)
                ctx.fillStyle = barColor

                const count = Math.floor(width / 5)

                for (let i = 0; i < count; i++) {
                    const value = history[history.length - 1 - i] ?? 0.05
                    const barHeight = Math.max(2, value * height * 0.8)
                    ctx.globalAlpha = 0.4 + value * 0.6
                    ctx.beginPath()
                    ctx.roundRect(
                        width - (i + 1) * 5,
                        (height - barHeight) / 2,
                        3,
                        barHeight,
                        1.5,
                    )
                    ctx.fill()
                }
            }

            frame = requestAnimationFrame(draw)
        } catch {
            // Metering is optional. The recorder still owns the microphone.
        }

        return () => {
            cancelAnimationFrame(frame)
            void audio?.close().catch(() => {})
        }
    }, [stream])

    return (
        <canvas
            ref={canvasRef}
            aria-hidden="true"
            className="block h-9 w-full text-brand"
        />
    )
}
