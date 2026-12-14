import {
    test,
    expect,
    initialQuestion,
    answer,
    renderedAnswer,
    scenario,
    calls,
    scan,
    expectDraft,
} from './fixtures'

const genreQuestion = 'How are games and genres related?'

test('initial page shows two suggestions and makes no chat request', async ({
    page,
    request,
}, info) => {
    await page.goto('/')
    const field = page.getByRole('textbox', { name: 'Your question' })
    await expectDraft(field, '')
    await expect(field.getByText('Ask Lootern', { exact: true })).toBeVisible()

    const prompt = page.getByRole('heading', {
        name: 'Ask anything about Steam games',
    })

    await expect(prompt).toBeInViewport({ ratio: 1 })
    const wordmark = page.getByRole('link', { name: 'lootern.' })
    await expect(wordmark).toBeVisible()
    await expect(page.locator('main > header')).toHaveCount(0)

    const [logoBox, promptBox, emptyBox, threadBox] = await Promise.all([
        wordmark.boundingBox(),
        prompt.boundingBox(),
        prompt.locator('..').boundingBox(),
        page.locator('[data-slot="message-scroller"]').boundingBox(),
    ])

    if (!logoBox || !promptBox || !emptyBox || !threadBox)
        throw new Error('Expected a visible empty chat')
    expect(threadBox.y).toBe(0)
    expect(logoBox.y + logoBox.height).toBeLessThan(promptBox.y)
    expect(emptyBox.x + emptyBox.width / 2).toBeCloseTo(
        threadBox.x + threadBox.width / 2,
        1,
    )
    expect(emptyBox.y + emptyBox.height / 2).toBeCloseTo(
        threadBox.y + threadBox.height / 2,
        1,
    )
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeDisabled()
    await expect(
        page.getByText('Explore the data available to Lootern.', {
            exact: false,
        }),
    ).toHaveCount(0)
    await expect(
        page.getByText('A first look inside', { exact: false }),
    ).toHaveCount(0)
    const suggestions = page.getByRole('group', { name: 'Suggested questions' })
    await expect(suggestions.getByRole('button')).toHaveCount(2)

    for (const question of [initialQuestion, genreQuestion]) {
        const suggestion = suggestions.getByRole('button', { name: question })
        await expect(suggestion).toBeInViewport({ ratio: 1 })
        expect(
            await suggestion.evaluate(
                (button) =>
                    parseFloat(getComputedStyle(button).borderTopLeftRadius) >=
                    button.getBoundingClientRect().height / 2,
            ),
        ).toBe(true)
    }

    await scan(page, info, 'initial')
    expect(await calls(request)).toEqual([])
})

for (const question of [
    initialQuestion,
    genreQuestion,
    'Describe the synthetic game table.',
]) {
    test(`submits exactly once: ${question}`, async ({
        page,
        request,
    }, info) => {
        await page.goto('/')
        const field = page.getByRole('textbox', { name: 'Your question' })
        await expectDraft(field, '')

        if (question === initialQuestion || question === genreQuestion) {
            await page.getByRole('button', { name: question }).click()
        } else {
            await field.fill(question)
            await page.getByRole('button', { name: 'Ask Lootern' }).click()
        }

        await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
            renderedAnswer,
        )

        const responseBox = await page
            .getByRole('article', { name: 'Answer' })
            .boundingBox()

        const inputBox = await field.boundingBox()
        expect(responseBox).not.toBeNull()
        expect(inputBox).not.toBeNull()
        expect(responseBox!.y + responseBox!.height).toBeLessThan(inputBox!.y)
        await expect(
            page.getByRole('group', { name: 'Suggested questions' }),
        ).toHaveCount(0)
        await expect(
            page.getByRole('heading', {
                name: 'Ask anything about Steam games',
            }),
        ).toHaveCount(0)
        await expect(page.getByRole('link', { name: 'lootern.' })).toHaveCount(
            0,
        )
        await expect(field).toBeEnabled()
        await expectDraft(field, '')
        await expect(
            page.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeDisabled()
        expect(await calls(request)).toEqual([question])
        await expect(page.locator('[data-slot=message-header]')).toHaveCount(0)
        await expect(
            page.locator('[data-slot=message-footer] time'),
        ).toHaveCount(2)
        const questionBubble = page.getByText(question, { exact: true })
        await expect(questionBubble).toHaveCSS(
            'background-color',
            'rgb(251, 184, 40)',
        )
        await expect(questionBubble).toHaveCSS('color', 'rgb(18, 18, 18)')
        await scan(page, info, 'answer')
    })
}

for (const value of ['', '   ']) {
    test(`rejects ${value ? 'whitespace-only' : 'empty'} input`, async ({
        page,
        request,
    }, info) => {
        await page.goto('/')
        const field = page.getByRole('textbox', { name: 'Your question' })
        await field.fill(value)
        await expectDraft(field, value)
        await expect(
            page.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeDisabled()
        await scan(page, info, value ? 'whitespace' : 'empty')
        expect(await calls(request)).toEqual([])
        await field.fill('A valid synthetic question')
        await expect(
            page.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeEnabled()
    })
}

test('holds the pending state and prevents duplicate submissions', async ({
    page,
    request,
}, info) => {
    await scenario(request, 'pending')
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()

    try {
        await expect(
            page.getByRole('textbox', { name: 'Your question' }),
        ).toBeDisabled()
        const send = page.getByRole('button', { name: 'Working…' })
        await expect(send).toBeDisabled()
        const status = page.getByText('The agent is checking your question.')
        await expect(status).toBeVisible()
        await page.emulateMedia({ reducedMotion: 'no-preference' })
        await expect(status).toHaveCSS('animation-name', 'tw-shimmer')
        await page.emulateMedia({ reducedMotion: 'reduce' })
        await expect(status).toHaveCSS('animation-name', 'none')
        await expect(status).toHaveCSS('background-image', 'none')
        await expect(status).toHaveCSS(
            '-webkit-text-fill-color',
            'rgb(163, 163, 163)',
        )
        await page.emulateMedia({ reducedMotion: 'no-preference' })
        await page.keyboard.press('Enter')
        await scan(page, info, 'pending')
        expect(await calls(request)).toEqual([initialQuestion])
    } finally {
        expect((await request.post('/__fixture/release')).ok()).toBe(true)
        await expect(
            page.getByRole('article', { name: 'Answer' }),
        ).toBeVisible()
    }
})

test('shows the API error, retains the question, and permits resubmission', async ({
    page,
    request,
}, info) => {
    await scenario(request, 'error-once')
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(page.getByRole('alert')).toContainText(
        'Synthetic service unavailable.',
    )
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toHaveText(initialQuestion)
    await scan(page, info, 'error')
    // Keyboard focus can return to both controls after an error.
    await page.getByRole('textbox', { name: 'Your question' }).focus()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: /^Grammar/ })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: /^Model: Gemini 3\.5 Flash-Lite · / }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )
    await expect(page.getByRole('alert')).toHaveCount(0)
    expect(await calls(request)).toEqual([initialQuestion, initialQuestion])
    await scan(page, info, 'recovered')
})

test('supports keyboard submission and literal editor newlines', async ({
    page,
    request,
}, info) => {
    await page.goto('/')
    // Initialization keeps the composer read-only until its conversation is ready.
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toBeEditable()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('region', { name: 'Conversation', exact: true }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('link', { name: 'lootern.' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: initialQuestion }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: genreQuestion }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    const field = page.getByRole('textbox', { name: 'Your question' })
    await expect(field).toBeFocused()
    await field.fill('First line')
    await page.keyboard.press('End')
    await page.keyboard.press('Enter')
    await page.keyboard.type('Second line')
    await expectDraft(field, 'First line\nSecond line')
    expect(await calls(request)).toEqual([])
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: /^Grammar/ })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: /^Model: Gemini 3\.5 Flash-Lite · / }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )
    // A new draft restores the send button to the keyboard tab order.
    await field.fill('Next question')
    await field.focus()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: /^Grammar/ })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: /^Model: Gemini 3\.5 Flash-Lite · / }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeFocused()
    expect(await calls(request)).toEqual(['First line\nSecond line'])
    await scan(page, info, 'keyboard-answer')
})

test('long literal answers fit the viewport and allow keyboard scrolling', async ({
    page,
    request,
}, info) => {
    await scenario(request, 'long')
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    const region = page.getByRole('article', { name: 'Answer' })
    await expect(region).toContainText('Synthetic table 79:')

    const viewport = page.getByRole('region', {
        name: 'Conversation',
        exact: true,
    })

    await viewport.focus()
    await expect(viewport).toBeFocused()
    const previousScroll = await viewport.evaluate((node) => node.scrollTop)
    await viewport.press('PageDown')
    await expect
        .poll(() => viewport.evaluate((node) => node.scrollTop))
        .toBeGreaterThan(previousScroll)
    await viewport.press('End')
    await expect(
        page.getByRole('button', { name: 'Copy answer' }),
    ).toBeInViewport()
    await page.getByRole('textbox', { name: 'Your question' }).focus()
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
    ).toBe(true)
    await scan(page, info, 'long-answer')
})

test('browser-client malformed response is reported without an answer', async ({
    page,
}) => {
    await page.route('**/api/chat', (route) =>
        route.fulfill({ json: { answer: 123 } }),
    )
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(page.getByRole('alert')).toContainText('unexpected response')
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(0)
})

test('browser-client network failure permits retry', async ({ page }) => {
    await page.route('**/api/chat', (route) => route.abort('failed'))
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(page.getByRole('alert')).toContainText(
        'You can send your question again.',
    )
    await page.unroute('**/api/chat')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )
})

test('keeps completed turns on screen while sending independent requests', async ({
    page,
    request,
}, info) => {
    const payloads: unknown[] = []
    page.on('request', (request) => {
        if (request.url().endsWith('/api/chat'))
            payloads.push(request.postDataJSON())
    })
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(
        page.getByRole('article', { name: 'Answer', exact: true }),
    ).toHaveText(renderedAnswer)
    const field = page.getByRole('textbox', { name: 'Your question' })
    await expectDraft(field, '')
    await field.fill('Find Half-Life')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(
        page.getByRole('article', { name: 'Answer', exact: true }),
    ).toHaveCount(2)
    await expect(page.getByText(initialQuestion, { exact: true })).toHaveCount(
        1,
    )
    await expect(
        page.getByText('Find Half-Life', { exact: true }),
    ).toBeVisible()
    expect(payloads).toEqual([
        { message: initialQuestion, history: [] },
        { message: 'Find Half-Life', history: [] },
    ])
    expect(await calls(request)).toEqual([initialQuestion, 'Find Half-Life'])
    await scan(page, info, 'multiple-turns')

    const viewport = page.getByRole('region', { name: 'Conversation' })
    // Simulate a jump with no scroll room, even with the scroller's anchor spacer.
    await viewport.evaluate((el) => {
        el.style.overflowY = 'clip'
    })
    await expect(
        page.getByText('Find Half-Life', { exact: true }),
    ).toBeInViewport()
    const map = page.getByRole('navigation', { name: 'Conversation map' })
    const first = map.getByRole('button', { name: initialQuestion })
    const second = map.getByRole('button', { name: 'Find Half-Life' })
    await second.click()
    await expect(viewport).toHaveJSProperty('scrollTop', 0)
    await expect(second).toHaveAttribute('aria-current', 'true')
    await expect(second.locator('span')).toHaveCSS(
        'background-color',
        'rgb(251, 184, 40)',
    )
    await expect(first).not.toHaveAttribute('aria-current', 'true')

    await page.reload()
    await expect(
        page.getByRole('article', { name: 'Answer', exact: true }),
    ).toHaveCount(0)
})

test('scrolls the thread without moving the composer off screen', async ({
    page,
    request,
}, info) => {
    await scenario(request, 'long')
    await page.goto('/')
    const field = page.getByRole('textbox', { name: 'Your question' })
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(
        page.getByRole('article', { name: 'Answer', exact: true }),
    ).toContainText('Synthetic table 79:')

    const viewport = page.getByRole('region', {
        name: 'Conversation',
        exact: true,
    })

    const scrollGutter = await viewport.evaluate((element) => {
        const rightEdge =
            element.getBoundingClientRect().left +
            element.clientLeft +
            element.clientWidth

        const messages = element.querySelectorAll(
            '[data-slot="message-scroller-item"]',
        )

        return (
            rightEdge -
            Math.max(
                ...Array.from(
                    messages,
                    (message) => message.getBoundingClientRect().right,
                ),
            )
        )
    })

    expect(scrollGutter).toBeGreaterThanOrEqual(20)

    await viewport.focus()
    await page.keyboard.press('Home')
    const jump = page.getByRole('button', { name: 'Scroll to end' })
    await expect(jump).toBeVisible()
    await jump.click()
    await expect(
        page.getByRole('button', { name: 'Copy answer' }),
    ).toBeInViewport()
    await expect(field).toBeInViewport()
    await field.fill('Another independent question')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(
        page.getByRole('article', { name: 'Answer', exact: true }),
    ).toHaveCount(2)
    await expect(
        page.getByText('Another independent question', { exact: true }),
    ).toBeInViewport()
    await expect(field).toBeInViewport()
    await scan(page, info, 'long-thread')
})

test('the conversation map clears the top fade and follows a touch drag', async ({
    page,
    request,
}) => {
    await scenario(request, 'long')
    await page.goto('/')
    const field = page.getByRole('textbox', { name: 'Your question' })
    const send = page.getByRole('button', { name: 'Ask Lootern' })

    for (const [index, question] of [
        'First question',
        'Second question',
        'Third question',
    ].entries()) {
        await field.fill(question)
        await send.click()
        await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(
            index + 1,
        )
    }

    const viewport = page.getByRole('region', { name: 'Conversation' })
    const map = page.getByRole('navigation', { name: 'Conversation map' })
    const first = map.getByRole('button', { name: 'First question' })
    const second = map.getByRole('button', { name: 'Second question' })
    const third = map.getByRole('button', { name: 'Third question' })

    async function questionInset(index: number) {
        return viewport.evaluate((element, index) => {
            const question = element.querySelectorAll('[data-map-turn]')[index]

            return (
                question.getBoundingClientRect().top -
                element.getBoundingClientRect().top
            )
        }, index)
    }

    await second.click()
    await expect(second).toHaveAttribute('aria-current', 'true')
    await expect
        .poll(async () => Math.abs((await questionInset(1)) - 42))
        .toBeLessThanOrEqual(1)

    const client = await page.context().newCDPSession(page)
    const secondBox = (await second.boundingBox())!
    const thirdBox = (await third.boundingBox())!
    const x = secondBox.x + secondBox.width / 2

    await client.send('Input.dispatchTouchEvent', {
        type: 'touchStart',
        touchPoints: [{ x, y: secondBox.y + secondBox.height / 2 }],
    })
    await client.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: [{ x: x + 32, y: thirdBox.y + thirdBox.height / 2 }],
    })
    await client.send('Input.dispatchTouchEvent', {
        type: 'touchEnd',
        touchPoints: [],
    })
    await expect(third).toHaveAttribute('aria-current', 'true')
    await expect
        .poll(async () => Math.abs((await questionInset(2)) - 42))
        .toBeLessThanOrEqual(1)

    await viewport.focus()
    await viewport.press('Home')
    await expect(first).toHaveAttribute('aria-current', 'true')
    await expect(viewport).toHaveJSProperty('scrollTop', 0)
})

test('copies questions and answers with confirmation', async ({
    page,
    context,
    baseURL,
}, info) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write'], {
        origin: baseURL,
    })
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )

    const timestamps = await page
        .locator('time')
        .evaluateAll((elements) =>
            elements.map((element) => element.getAttribute('datetime')),
        )

    expect(timestamps).toHaveLength(2)

    for (const timestamp of timestamps)
        expect(Number.isNaN(Date.parse(timestamp!))).toBe(false)
    const questionCopy = page.getByRole('button', { name: 'Copy question' })
    await questionCopy.click()
    await expect(questionCopy.locator('[data-symbol="check"]')).toBeVisible()
    await expect(questionCopy).toHaveText('')
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
        initialQuestion,
    )
    const answerCopy = page.getByRole('button', { name: 'Copy answer' })
    await answerCopy.focus()
    await page.keyboard.press('Enter')
    await expect(answerCopy.locator('[data-symbol="check"]')).toBeVisible()
    await expect(answerCopy).toHaveText('')
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
        answer,
    )
    await scan(page, info, 'copied')
    await expect(
        answerCopy.locator('[data-symbol="content_copy"]'),
    ).toBeVisible()
    expect(
        await page
            .locator('time')
            .evaluateAll((elements) =>
                elements.map((element) => element.getAttribute('datetime')),
            ),
    ).toEqual(timestamps)
})

test('model selector changes Gemini thinking, resets to Low, and supports keyboard dismissal', async ({
    page,
    request,
}, info) => {
    const violations: string[] = []
    page.on('console', (message) => {
        if (message.text().includes('Content Security Policy'))
            violations.push(message.text())
    })
    await page.goto('/')

    const selector = page.getByRole('button', {
        name: /^Model: Gemini 3\.5 Flash-Lite · /,
    })

    await expect(selector).toBeEnabled()
    await selector.focus()
    await page.keyboard.press('Enter')
    const panel = page.getByRole('dialog', { name: 'Model' })
    await expect(panel).toBeVisible()
    await expect(selector).toHaveAccessibleName(
        'Model: Gemini 3.5 Flash-Lite · Low',
    )
    const name = 'Gemini 3.5 Flash-Lite'
    await expect(selector.getByText(name)).toHaveCSS(
        'color',
        'rgb(255, 255, 255)',
    )
    await expect(panel.getByText(name)).toHaveCSS('color', 'rgb(255, 255, 255)')
    await expect(selector).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')

    const horizontalEdges = async () => {
        const [button, popup] = await Promise.all([
            selector.boundingBox(),
            panel.boundingBox(),
        ])

        if (!button || !popup)
            throw new Error('Expected the open model selector')

        return {
            anchor: Math.round(button.x + button.width),
            panel: Math.round(popup.x + popup.width),
        }
    }

    const selectorWidth = async (level: string) => {
        const button = await selector.boundingBox()

        const label = await selector
            .getByText(level, { exact: true })
            .boundingBox()

        if (!button || !label)
            throw new Error('Expected the expanded model selector')
        expect(button.x + button.width - label.x - label.width).toBeCloseTo(6)

        return button.width
    }

    const initial = await horizontalEdges()
    const lowWidth = await selectorWidth('Low')
    expect(initial.panel).toBe(initial.anchor)
    const slider = panel.getByRole('slider', { name: 'Thinking level' })
    const reset = panel.getByRole('button', { name: 'Reset to default (Low)' })
    await expect(slider).toHaveAttribute('aria-valuetext', 'Low')
    await slider.click({ position: { x: 5, y: 14 } })
    await expect(slider).toHaveAttribute('aria-valuetext', 'Minimal')
    expect(
        await slider.evaluate((element) =>
            element.parentElement
                ? getComputedStyle(element.parentElement).boxShadow
                : null,
        ),
    ).toBe('none')
    await expect.poll(horizontalEdges).toEqual(initial)
    const minimalWidth = await selectorWidth('Minimal')
    expect(minimalWidth).toBeGreaterThan(lowWidth)
    await slider.press('ArrowRight')
    await slider.press('ArrowRight')
    await expect(slider).toHaveAttribute('aria-valuetext', 'Medium')
    await expect.poll(horizontalEdges).toEqual(initial)
    await slider.press('End')
    await expect(slider).toHaveAttribute('aria-valuetext', 'High')
    await expect.poll(horizontalEdges).toEqual(initial)
    await expect(selector).toHaveAccessibleName(
        'Model: Gemini 3.5 Flash-Lite · High',
    )
    expect(await selectorWidth('High')).toBeLessThan(minimalWidth)
    await reset.click()
    await expect(slider).toHaveAttribute('aria-valuetext', 'Low')
    await expect(selector).toHaveAccessibleName(
        'Model: Gemini 3.5 Flash-Lite · Low',
    )
    expect(await selectorWidth('Low')).toBe(lowWidth)
    await slider.press('End')

    for (const control of [selector, panel]) {
        await expect(control.locator('img')).toBeVisible()
        await expect
            .poll(() =>
                control
                    .locator('img')
                    .evaluate((image) =>
                        image instanceof HTMLImageElement
                            ? image.naturalWidth
                            : 0,
                    ),
            )
            .toBeGreaterThan(0)
    }

    await scan(page, info, 'model-selector')
    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
    await expect(selector).toBeFocused()
    await selector.click()
    await expect(panel).toBeVisible()
    await selector.click()
    await expect(panel).toHaveCount(0)
    await expect(selector).toBeFocused()
    expect(await calls(request)).toEqual([])

    const sent = page.waitForRequest(
        (request) =>
            request.url().endsWith('/api/chat') && request.method() === 'POST',
    )

    await page.getByRole('button', { name: initialQuestion }).click()
    expect((await sent).postData()).toContain('"thinking_level":"high"')
    await expect(page.getByText(renderedAnswer, { exact: true })).toBeVisible()
    expect(violations).toEqual([])
})

test('model selector collapses to a single brain icon when its row runs out of room', async ({
    page,
}) => {
    await page.setViewportSize({ width: 420, height: 812 })
    await page.goto('/')

    const selector = page.getByRole('button', {
        name: 'Model: Gemini 3.5 Flash-Lite · Low',
    })

    const modelName = selector.getByText('Gemini 3.5 Flash-Lite')
    const brain = selector.locator('[data-symbol="neurology"]')
    const grammar = page.locator('[data-grammar-controls]')
    await expect(modelName).toBeVisible()
    await expect(brain).toBeHidden()

    await grammar.evaluate((control) =>
        control.style.setProperty('width', '180px'),
    )
    await expect(brain).toBeVisible()
    await expect(modelName).toBeHidden()
    await expect(selector.locator('img')).toBeHidden()
    await expect(selector.getByText('·', { exact: true })).toBeHidden()
    await expect(selector.getByText('Low', { exact: true })).toBeHidden()
    await expect(selector).toBeInViewport({ ratio: 1 })
    await selector.click()
    const panel = page.getByRole('dialog', { name: 'Model' })
    await expect(panel).toBeVisible()
    await expect(panel.getByText('Gemini 3.5 Flash-Lite')).toBeVisible()
    await page.keyboard.press('Escape')

    await grammar.evaluate((control) => control.style.removeProperty('width'))
    await expect(modelName).toBeVisible()
    await expect(brain).toBeHidden()

    await modelName.evaluate((name) =>
        name.style.setProperty('font-size', '30px'),
    )
    await expect(brain).toBeVisible()
    await modelName.evaluate((name) => name.style.removeProperty('font-size'))
    await expect(modelName).toBeVisible()
    await expect(brain).toBeHidden()
})

test('composer and model selector space shrink continuously as the viewport narrows', async ({
    page,
}) => {
    await page.setViewportSize({ width: 1280, height: 812 })
    await page.goto('/')
    const composer = page.locator('form [data-slot="input-group"]')
    const selector = page.getByRole('button', { name: /^Model:/ })
    const fullLabel = selector.getByText('Gemini 3.5 Flash-Lite')
    await expect(fullLabel).toBeVisible()

    const initial = await composer.boundingBox()

    if (!initial) throw new Error('Expected a visible composer')

    let previousClearance = Infinity

    for (const width of [
        1280, 827, 826, 825, 520, 501, 500, 499, 361, 360, 359, 320,
    ]) {
        await page.setViewportSize({ width, height: 812 })
        const bounds = await composer.boundingBox()

        if (!bounds) throw new Error('Expected a visible composer')

        const clearance = await fullLabel.evaluate((name) => {
            const label = name.parentElement
            const slot = name.closest('button')?.parentElement

            if (!label || !slot) throw new Error('Expected the model selector')

            return (
                slot.getBoundingClientRect().width -
                label.getBoundingClientRect().width
            )
        })

        const expectedGutter = Math.max(16, (width - 794) / 2)
        expect(bounds.x, `left gutter at ${width}px`).toBe(expectedGutter)
        expect(
            width - bounds.x - bounds.width,
            `right gutter at ${width}px`,
        ).toBe(expectedGutter)
        expect(
            clearance,
            `selector clearance at ${width}px`,
        ).toBeLessThanOrEqual(previousClearance)
        expect(bounds.height, `composer height at ${width}px`).toBe(
            initial.height,
        )
        expect(
            bounds.y + bounds.height,
            `composer bottom edge at ${width}px`,
        ).toBe(initial.y + initial.height)
        previousClearance = clearance
    }
})

test('renders Markdown schema answers and contains wide code and tables', async ({
    page,
}, info) => {
    await page.route('**/api/chat', (route) =>
        route.fulfill({
            json: {
                request_id: 'markdown',
                answer:
                    '## Database\n\n- **`game`**: `appid`, `title`\n- **`category`**: `name`\n\n```sql\nSELECT ' +
                    'title, '.repeat(40) +
                    'appid FROM game;\n```\n\n| Table | Column |\n| --- | --- |\n| game | appid |',
                limitations: [],
            },
        }),
    )
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    const article = page.getByRole('article', { name: 'Answer' })
    await expect(
        article.getByRole('heading', { name: 'Database' }),
    ).toBeVisible()
    await expect(article.getByRole('listitem')).toHaveCount(2)
    await expect(article.locator('strong > code').first()).toHaveText('game')
    await expect(article.getByRole('table')).toBeVisible()
    await expect(article.locator('pre')).toHaveCSS('overflow-x', 'auto')
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
    ).toBe(true)
    await scan(page, info, 'markdown-answer')
})

test('completed tool activity expands with keyboard and keeps details inert', async ({
    page,
}, info) => {
    await page.route('**/api/chat', (route) =>
        route.fulfill({
            json: {
                request_id: 'tools',
                answer: 'The game table is available.',
                limitations: [],
                tool_calls: [
                    {
                        name: 'get_database_schema',
                        status: 'success',
                        summary: 'Inspected 15 tables',
                        details: 'game\ncategory',
                    },
                    {
                        name: 'execute_sql',
                        status: 'error',
                        summary: 'Tool did not complete successfully',
                        details:
                            '<script>alert(1)</script>\n' +
                            'A long detail '.repeat(300),
                    },
                ],
            },
        }),
    )
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    const tools = page.getByRole('group', { name: 'Tools used' })

    const schema = tools.getByRole('button', {
        name: 'Inspect database schema · Completed',
    })

    await expect(schema).toHaveAttribute('aria-expanded', 'false')
    await schema.focus()
    await page.keyboard.press('Enter')
    await expect(tools.getByText('Inspected 15 tables')).toBeVisible()
    const failure = tools.getByRole('button', { name: 'Execute SQL · Failed' })
    await failure.focus()
    await page.keyboard.press('Space')
    await expect(failure).toHaveAttribute('aria-expanded', 'true')
    await expect(tools.locator('script')).toHaveCount(0)
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
    ).toBe(true)
    await scan(page, info, 'tool-activity-expanded')
})
