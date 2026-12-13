import { z } from 'zod'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

const followup = process.env.LOOTERN_VOICE_SMOKE_WAV
const interruption = process.env.LOOTERN_VOICE_INTERRUPT_WAV
const sessions = process.env.LOOTERN_VOICE_SMOKE_SESSIONS === '2' ? 2 : 1

test.skip(
    !followup || !interruption,
    'Requires the running LiveKit and speech services and two spoken WAV fixtures',
)

declare global {
    interface Window {
        feedVoiceFixture: (path: string, measure?: boolean) => Promise<void>
        voiceFirstAudioMs?: number
    }
}

async function prepare(page: Page) {
    await page.route('**/voice-smoke-followup.wav', (route) =>
        route.fulfill({ path: followup, contentType: 'audio/wav' }),
    )
    await page.route('**/voice-smoke-interruption.wav', (route) =>
        route.fulfill({ path: interruption, contentType: 'audio/wav' }),
    )
    await page.addInitScript(() => {
        let audio: AudioContext
        let mic: MediaStreamAudioDestinationNode
        Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
            writable: true,
            configurable: true,
            value: async () => {
                audio = new AudioContext()
                mic = audio.createMediaStreamDestination()
                await audio.resume()

                return mic.stream
            },
        })
        window.feedVoiceFixture = async (path, measure) => {
            const recording = await fetch(path)
            const source = audio.createBufferSource()
            source.buffer = await audio.decodeAudioData(
                await recording.arrayBuffer(),
            )
            source.connect(mic)

            if (measure) {
                const track = document.querySelector('audio')?.srcObject

                if (!(track instanceof MediaStream))
                    throw new Error('Missing WebRTC audio track')

                const remote = audio.createMediaStreamSource(track)
                const analyzer = audio.createAnalyser()
                analyzer.fftSize = 512
                remote.connect(analyzer)
                const samples = new Float32Array(analyzer.fftSize)
                const end = audio.currentTime + source.buffer.duration

                const probe = () => {
                    analyzer.getFloatTimeDomainData(samples)

                    if (
                        audio.currentTime >= end &&
                        samples.some((sample) => Math.abs(sample) > 0.015)
                    ) {
                        window.voiceFirstAudioMs = Math.round(
                            (audio.currentTime - end) * 1000,
                        )
                        remote.disconnect()
                    } else {
                        requestAnimationFrame(probe)
                    }
                }

                requestAnimationFrame(probe)
            }

            source.start()
        }
    })
    await page.goto('/')
    await typeQuestion(page, 'What does the game catalog contain?')
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(1)
    await page.getByRole('button', { name: 'Start voice' }).click()
    await expect(page.getByText('Listening', { exact: true })).toBeVisible({
        timeout: 15_000,
    })
}

async function typeQuestion(page: Page, question: string) {
    const editor = page.getByRole('textbox', { name: 'Your question' })
    await expect(editor).toBeEditable()
    await editor.fill(question)
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
}

async function complete(page: Page) {
    await page.evaluate(() =>
        window.feedVoiceFixture('/voice-smoke-followup.wav', true),
    )
    // Completed replies render beneath the modal while the voice session runs.

    const answer = page.getByRole('article', {
        name: 'Answer',
        includeHidden: true,
    })

    const speaking = page.getByText('Speaking', { exact: true })
    await expect(speaking).toBeVisible({ timeout: 50_000 })
    await expect
        .poll(() => page.evaluate(() => window.voiceFirstAudioMs ?? 0))
        .toBeGreaterThan(0)
    console.log(
        'Browser speech-end-to-first-audio ms',
        await page.evaluate(() => window.voiceFirstAudioMs),
    )
    await expect(answer).toHaveCount(2)
    await page.evaluate(() =>
        window.feedVoiceFixture('/voice-smoke-interruption.wav'),
    )
    await expect(speaking).toBeHidden()
    await expect(page.locator('audio')).toHaveJSProperty('muted', true)
    await expect(answer).toHaveCount(3, { timeout: 50_000 })
    await page.getByRole('button', { name: 'Stop voice' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(3)
    await typeQuestion(page, 'Show the catalog again.')
    await expect(answer).toHaveCount(4)

    const handle = z
        .object({ conversation_id: z.string(), capability: z.string() })
        .parse(
            JSON.parse(
                (await page.evaluate(() =>
                    sessionStorage.getItem('lootern-conversation'),
                )) ?? '{}',
            ),
        )

    const response = await page.request.get(
        `/api/conversations/${handle.conversation_id}`,
        {
            headers: { Authorization: `Bearer ${handle.capability}` },
        },
    )

    expect(response.ok()).toBe(true)
    const snapshot: unknown = await response.json()

    const stored = z
        .object({
            turns: z.array(
                z.object({ submission_id: z.string(), message: z.string() }),
            ),
        })
        .parse(snapshot)

    expect(stored.turns).toHaveLength(4)
    expect(new Set(stored.turns.map((turn) => turn.submission_id)).size).toBe(4)
    expect(stored.turns[0].message).toBe('What does the game catalog contain?')
    expect(stored.turns[1].message).toMatch(/best reviews/i)
    expect(stored.turns[2].message).toMatch(/run on Linux/i)
    expect(stored.turns[3].message).toBe('Show the catalog again.')
}

test('typed question, spoken follow-up, barge-in, and typing share one conversation', async ({
    browser,
    baseURL,
}) => {
    test.setTimeout(135_000)

    const contexts = await Promise.all(
        Array.from({ length: sessions }, () => browser.newContext({ baseURL })),
    )

    try {
        const pages = await Promise.all(
            contexts.map((context) => context.newPage()),
        )

        await Promise.all(pages.map(prepare))
        await Promise.all(pages.map(complete))
    } finally {
        await Promise.all(contexts.map((context) => context.close()))
    }
})
