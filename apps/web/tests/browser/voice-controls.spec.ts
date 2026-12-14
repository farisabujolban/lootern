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

test('composer controls keep their size and alignment across resizes', async ({
    page,
    request,
}) => {
    const reset = await request.post('/__fixture/reset', {
        data: { mode: 'success', memory: true },
    })

    expect(reset.ok()).toBe(true)
    await page.setViewportSize({ width: 1280, height: 812 })
    await page.goto('/')

    const logo = page.getByRole('link', { name: 'lootern.' })
    const selector = page.getByRole('button', { name: /^Model:/ })
    const modelName = selector.getByText('Gemini 3.5 Flash-Lite')
    const brain = selector.locator('[data-symbol="neurology"]')
    const composer = page.locator('form [data-slot="input-group"]')
    const grammar = page.getByRole('button', { name: /^Grammar / })
    const mic = page.getByRole('button', { name: 'Dictate into composer' })
    const voice = page.getByRole('button', { name: 'Start voice' })
    await expect(page.getByRole('button', { name: 'Reset chat' })).toHaveCount(
        0,
    )
    const controls = [grammar, mic, voice]

    const supportsHover = await page.evaluate(
        () => matchMedia('(hover: hover)').matches,
    )

    await expect(modelName).toBeVisible()

    if (supportsHover) {
        for (const control of [grammar, mic, selector]) {
            await control.hover()
            await expect(control).toHaveCSS(
                'background-color',
                'rgb(69, 69, 69)',
            )
        }

        await logo.hover()
    }

    for (const width of [1280, 501, 500, 361, 360, 320]) {
        await page.setViewportSize({ width, height: 812 })
        await expect(logo).toHaveCSS('height', '36px')
        await expect(logo).toHaveCSS('font-size', '36px')
        await expect(selector).toHaveCSS('height', '36px')

        for (const button of controls) {
            await expect(button).toHaveCSS('width', '36px')
            await expect(button).toHaveCSS('height', '36px')
            await expect(button).toBeInViewport({ ratio: 1 })
            await expect(button.locator('svg')).toHaveCSS('width', '20px')
            await expect(button.locator('svg')).toHaveCSS('height', '20px')
        }

        const [composerBox, modelBox, micBox, voiceBox] = await Promise.all([
            composer.boundingBox(),
            selector.boundingBox(),
            mic.boundingBox(),
            voice.boundingBox(),
        ])

        if (!composerBox || !modelBox || !micBox || !voiceBox) {
            throw new Error('Expected the composer controls to be visible')
        }

        expect(micBox.x - modelBox.x - modelBox.width).toBe(8)
        expect(voiceBox.x - micBox.x - micBox.width).toBe(8)
        expect(
            composerBox.x + composerBox.width - voiceBox.x - voiceBox.width,
        ).toBe(9)
    }

    await expect(brain).toBeVisible()
    await expect(selector).toHaveCSS('width', '36px')
    await expect(modelName).toBeHidden()
    await expect(selector).toBeInViewport({ ratio: 1 })

    if (supportsHover) {
        await selector.hover()
        await expect(selector).toHaveCSS('background-color', 'rgb(69, 69, 69)')
    }

    await grammar.click()

    const closeReview = page.getByRole('button', {
        name: 'Close grammar review',
    })

    await expect(closeReview).toHaveCSS('background-color', 'rgb(43, 43, 43)')

    if (supportsHover) {
        await closeReview.hover()
        await expect(closeReview).toHaveCSS(
            'background-color',
            'rgb(69, 69, 69)',
        )
    }
})

test('voice floats over scrolling chat and the composer button becomes stop', async ({
    page,
    request,
}) => {
    const reset = await request.post('/__fixture/reset', {
        data: { mode: 'long', memory: true },
    })

    expect(reset.ok()).toBe(true)

    const voice = page.getByRole('region', { name: 'Voice mode' })
    const conversation = page.getByLabel('Conversation', { exact: true })
    const editor = page.getByRole('textbox', { name: 'Your question' })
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
        const start = page.getByRole('button', { name: 'Start voice' })
        const model = page.getByRole('button', { name: /^Model:/ })

        const dictation = page.getByRole('button', {
            name: 'Dictate into composer',
        })

        const [modelBox, dictationBox, voiceBox] = await Promise.all([
            model.boundingBox(),
            dictation.boundingBox(),
            start.boundingBox(),
        ])

        expect(dictationBox!.x - modelBox!.x - modelBox!.width).toBe(8)
        expect(voiceBox!.x - dictationBox!.x - dictationBox!.width).toBe(8)
        await expect(start.locator('[data-symbol="graphic_eq"]')).toBeVisible()
        const previousChatHeight = (await conversation.boundingBox())!.height

        const startColor = await start.evaluate(
            (button) => getComputedStyle(button).backgroundColor,
        )

        await start.click()
        await expect(voice).toBeVisible()
        await expect(voice.getByRole('status')).toHaveText('Connecting')
        await expect(answer).toBeInViewport()
        await expect(editor).toBeEditable()
        const chatBox = (await conversation.boundingBox())!
        const orbBox = (await voice.boundingBox())!
        expect(orbBox.height).toBeCloseTo(orbBox.width)
        expect(
            await voice.locator(':scope > [aria-hidden="true"]').boundingBox(),
        ).toEqual(orbBox)
        const editorBox = (await editor.boundingBox())!
        expect(chatBox.height).toBeCloseTo(previousChatHeight)
        expect(orbBox.y).toBeGreaterThan(chatBox.y)
        expect(orbBox.y + orbBox.height).toBeLessThanOrEqual(
            chatBox.y + chatBox.height,
        )
        expect(orbBox.y + orbBox.height).toBeLessThan(editorBox.y)

        const end = page.getByRole('button', { name: 'Stop voice' })
        await expect(end).toBeFocused()
        expect(await end.boundingBox()).toEqual(voiceBox)
        await conversation.hover()
        await expect(end).toHaveCSS('background-color', startColor)
        await expect(end.locator('svg')).toBeVisible()
        await expect(voice.getByRole('button')).toHaveCount(0)
        const x = orbBox.x + orbBox.width / 2
        await conversation.evaluate((viewport) => {
            viewport.scrollTop = 0
        })
        await page.mouse.wheel(0, 240)
        await expect
            .poll(() => conversation.evaluate((viewport) => viewport.scrollTop))
            .toBeGreaterThan(0)
        await expect
            .poll(() =>
                answer.evaluate(
                    (message, point) =>
                        message.contains(
                            document.elementFromPoint(point.x, point.y),
                        ),
                    { x, y: orbBox.y + orbBox.height / 2 },
                ),
            )
            .toBe(true)
        await page.getByRole('button', { name: 'Scroll to end' }).click()
        await expect
            .poll(async () => {
                const box = (await answer.boundingBox())!

                return box.y + box.height
            })
            .toBeLessThan(orbBox.y)

        await editor.fill('Show Steam reviews')
        await page.getByRole('button', { name: /^Grammar / }).click()
        const review = page.getByRole('region', { name: 'Grammar review' })
        await expect(review).toBeVisible()
        await expect(end).toBeEnabled()
        const reviewBox = (await review.boundingBox())!
        const y = Math.max(orbBox.y, reviewBox.y) + 2
        expect(y).toBeLessThan(
            Math.min(orbBox.y + orbBox.height, reviewBox.y + reviewBox.height),
        )
        expect(
            await review.evaluate(
                (panel, point) =>
                    panel.contains(document.elementFromPoint(point.x, point.y)),
                { x, y },
            ),
        ).toBe(true)
        await review
            .getByRole('button', { name: 'Close grammar review' })
            .click()
        await end.click()
        await expect(voice).toHaveCount(0)
        await expectDraft(editor, 'Show Steam reviews')
        await expect(answer).toHaveCount(1)
    } finally {
        completeDispatch()
    }

    await editor.fill('')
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

    const finish = page.getByRole('button', { name: 'Finish dictation' })
    const cancel = page.getByRole('button', { name: 'Cancel dictation' })
    await expect(finish).toHaveCSS('background-color', 'rgb(36, 36, 36)')
    await expect(cancel).toHaveCSS('background-color', 'rgb(43, 43, 43)')

    if (await page.evaluate(() => matchMedia('(hover: hover)').matches)) {
        for (const control of [finish, cancel]) {
            await control.hover()
            await expect(control).toHaveCSS(
                'background-color',
                'rgb(69, 69, 69)',
            )
        }
    }

    const originalViewport = page.viewportSize()!
    await page.setViewportSize({ ...originalViewport, width: 320 })

    const controls = [
        page.getByRole('button', { name: /^Grammar / }),
        page.getByRole('button', { name: /^Model:/ }),
        finish,
        cancel,
        page.getByRole('button', { name: 'Ask Lootern' }),
    ]

    for (const control of controls) {
        await expect(control).toBeInViewport({ ratio: 1 })
    }

    await expect
        .poll(async () => {
            const boxes = await Promise.all(
                controls.map((control) => control.boundingBox()),
            )

            const centers = boxes.map((box) => box!.y + box!.height / 2)

            return Math.max(...centers) - Math.min(...centers)
        })
        .toBeLessThanOrEqual(0.5)

    const modelLabel = page
        .getByRole('button', { name: /^Model:/ })
        .getByText('Gemini 3.5 Flash-Lite')

    expect(
        await modelLabel.evaluate(
            (label) => label.scrollWidth <= label.clientWidth,
        ),
    ).toBe(true)
    await page.setViewportSize(originalViewport)
    await expect(page.locator('body')).toHaveAttribute(
        'data-microphone-requests',
        '1',
    )
    await expect(page.getByRole('region', { name: 'Voice mode' })).toHaveCount(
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
