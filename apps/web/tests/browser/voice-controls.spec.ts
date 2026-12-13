import { calls, expect, expectDraft, initialQuestion, test } from './fixtures'

test.beforeEach(async ({ page }) => {
    // The synthetic fixture runs with voice disabled. Match the enabled page's media policy.
    await page.route('**/', async (route) => {
        const response = await route.fetch()
        const headers = response.headers()
        const policy = headers['content-security-policy']

        await route.fulfill({
            response,
            headers: {
                ...headers,
                'content-security-policy': `${policy}; media-src 'self' blob:`,
            },
        })
    })
    await page.route('**/api/voice', (route) =>
        route.fulfill({ json: { enabled: true } }),
    )
})

test('voice covers the chat and the X returns to the same thread', async ({
    page,
    request,
}) => {
    const reset = await request.post('/__fixture/reset', {
        data: { mode: 'success', memory: true },
    })

    expect(reset.ok()).toBe(true)

    const dialog = page.getByRole('dialog', { name: 'Voice mode' })
    const answer = page.getByRole('article', { name: 'Answer' })
    let completeDispatch!: () => void

    const closeRequested = new Promise<void>((resolve) => {
        completeDispatch = resolve
    })

    await page.route('**/api/conversations/*/voice', async (route) => {
        await closeRequested
        await route.fulfill({ status: 503 })
    })

    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(answer).toHaveCount(1)

    try {
        await page.getByRole('button', { name: 'Start voice' }).click()
        await expect(dialog).toBeVisible()
        await expect(dialog.getByRole('status')).toHaveText('Connecting')
        expect(
            await dialog.evaluate((element) => element.matches(':modal')),
        ).toBe(true)
        expect(await dialog.boundingBox()).toEqual({
            x: 0,
            y: 0,
            ...page.viewportSize(),
        })
        expect(
            await dialog.evaluate((element) =>
                element.contains(document.elementFromPoint(10, 10)),
            ),
        ).toBe(true)
        const end = dialog.getByRole('button', { name: 'Stop voice' })
        await expect(end).toBeFocused()
        await end.click()
        await expect(dialog).toHaveCount(0)
        await expect(answer).toHaveCount(1)
    } finally {
        completeDispatch()
    }

    await expect(
        page.getByRole('button', { name: 'Start voice' }),
    ).toBeEnabled()
})

test('dictation inserts at the cursor and waits for Send', async ({
    page,
    request,
}) => {
    await page.addInitScript(() => {
        let requests = 0
        const context = new AudioContext()
        const destination = context.createMediaStreamDestination()
        Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
            writable: true,
            configurable: true,
            value: () => {
                document.body.dataset.microphoneRequests = String(++requests)

                return Promise.resolve(destination.stream)
            },
        })
    })
    await page.route('**/api/voice/dictate', (route) =>
        route.fulfill({ json: { transcript: 'recent Steam' } }),
    )
    await page.goto('/')
    const editor = page.getByRole('textbox', { name: 'Your question' })
    await editor.fill('Show reviews')
    await editor.press('Home')

    for (let count = 0; count < 5; count++) await editor.press('ArrowRight')

    const mic = page.getByRole('button', { name: 'Dictate into composer' })
    await mic.focus()
    await mic.press('Enter')
    await expect(page.getByText('Recording', { exact: true })).toBeVisible()
    const waveform = page.locator('form canvas')
    await expect(waveform).toBeVisible()
    await expect(page.locator('body')).toHaveAttribute(
        'data-microphone-requests',
        '1',
    )
    await expect(page.getByRole('dialog', { name: 'Voice mode' })).toHaveCount(
        0,
    )
    await page.getByRole('button', { name: 'Finish dictation' }).press('Enter')
    await expect(waveform).toHaveCount(0)
    await expectDraft(editor, 'Show recent Steam reviews')
    expect(await calls(request)).toEqual([])

    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(1)
    expect(await calls(request)).toEqual(['Show recent Steam reviews'])
})

test('read aloud plays and stops an earlier reply without creating a turn', async ({
    page,
    request,
}) => {
    await page.addInitScript(() => {
        class ObservedAudio extends AudioContext {
            override createBufferSource() {
                const source = super.createBufferSource()
                const start = source.start.bind(source)
                source.start = (when) => {
                    start(when)

                    if (source.buffer?.getChannelData(0)[0] === 0.25)
                        document.body.dataset.replyPlayback = 'playing'
                }

                return source
            }

            override async close() {
                await super.close()
                document.body.dataset.replyPlayback = 'stopped'
            }
        }

        Object.defineProperty(window, 'AudioContext', { value: ObservedAudio })
        const fetch = window.fetch.bind(window)
        window.fetch = (input, init) => {
            if (input !== '/api/voice/read?stream=true')
                return fetch(input, init)

            // Leave synthesis open. Playback must begin before the response ends.
            const pcm = new ReadableStream<Uint8Array>({
                start(controller) {
                    controller.enqueue(Uint8Array.of(0))
                    const rest = new Uint8Array(47_999)
                    rest[0] = 32
                    controller.enqueue(rest)
                    init?.signal?.addEventListener('abort', () => {
                        document.body.dataset.replyStream = 'aborted'
                        controller.close()
                    })
                },
            })

            return Promise.resolve(new Response(pcm))
        }
    })
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(1)
    const editor = page.getByRole('textbox', { name: 'Your question' })
    await editor.fill('Second question')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(2)

    const earlier = page
        .getByRole('button', { name: 'Read reply aloud' })
        .first()

    await earlier.focus()
    await earlier.press('Enter')
    await expect(page.locator('body')).toHaveAttribute(
        'data-reply-playback',
        'playing',
    )
    await page
        .getByRole('button', { name: 'Stop reading reply' })
        .press('Enter')
    await expect(page.locator('body')).toHaveAttribute(
        'data-reply-playback',
        'stopped',
    )
    await expect(page.locator('body')).toHaveAttribute(
        'data-reply-stream',
        'aborted',
    )
    expect(await calls(request)).toEqual([initialQuestion, 'Second question'])
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(2)
})
