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

test('initial page has an empty composer and a suggestion and makes no chat request', async ({
    page,
    request,
}, info) => {
    await page.goto('/')
    await expectDraft(page.getByRole('textbox', { name: 'Your question' }), '')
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
    await expect(
        page.getByRole('button', { name: initialQuestion }),
    ).toBeVisible()
    await scan(page, info, 'initial')
    expect(await calls(request)).toEqual([])
})

for (const question of [
    initialQuestion,
    'Describe the synthetic game table.',
]) {
    test(`submits exactly once: ${question}`, async ({
        page,
        request,
    }, info) => {
        await page.goto('/')
        const field = page.getByRole('textbox', { name: 'Your question' })
        await expectDraft(field, '')

        if (question === initialQuestion) {
            await page.getByRole('button', { name: initialQuestion }).click()
        } else {
            await field.fill(question)
            await page.getByRole('button', { name: 'Ask Lootern' }).click()
        }

        await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
            renderedAnswer,
        )
        await expect(page.getByRole('note')).toContainText(
            'Schema inspection only',
        )
        const responseBox = await page.getByRole('note').boundingBox()
        const inputBox = await field.boundingBox()
        expect(responseBox).not.toBeNull()
        expect(inputBox).not.toBeNull()
        expect(responseBox!.y + responseBox!.height).toBeLessThan(inputBox!.y)
        await expect(
            page.getByRole('group', { name: 'Suggested questions' }),
        ).toHaveCount(0)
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
    await expect(page.getByRole('link', { name: 'lootern.' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('region', { name: 'Conversation', exact: true }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: initialQuestion }),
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

    await page.getByRole('link', { name: 'lootern.' }).focus()
    await page.keyboard.press('Tab')
    await expect(viewport).toBeFocused()
    const previousScroll = await viewport.evaluate((node) => node.scrollTop)
    await viewport.press('PageDown')
    await expect
        .poll(() => viewport.evaluate((node) => node.scrollTop))
        .toBeGreaterThan(previousScroll)
    await viewport.press('End')
    await expect(page.getByRole('note')).toBeInViewport()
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

    await viewport.focus()
    await page.keyboard.press('Home')
    const jump = page.getByRole('button', { name: 'Scroll to end' })
    await expect(jump).toBeVisible()
    await jump.click()
    await expect(page.getByRole('note')).toBeInViewport()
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

test('general data notes collapse once while answer-specific warnings remain visible', async ({
    page,
}, info) => {
    const caveat =
        'Results describe only loaded catalog data; empty results do not establish absence from Steam.'

    const warning =
        'The row limit omitted results; this subset cannot establish a global total.'

    await page.route('**/api/chat', (route) =>
        route.fulfill({
            json: {
                request_id: 'data-notes',
                answer: 'Synthetic results.',
                limitations: [
                    caveat,
                    'NULL means unknown, not zero. Snapshot values do not establish historical trends or observation dates.',
                    'Price currency and free-to-play definitions are unresolved; DLC, derived ranking and similarity are unsupported.',
                    warning,
                ],
            },
        }),
    )
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    const summary = page.getByText('About this data', { exact: true })
    await expect(summary).toBeVisible()
    await expect(page.getByText(caveat, { exact: true })).toBeHidden()
    await expect(page.getByRole('note')).toHaveText(warning)
    await summary.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByText(caveat, { exact: true })).toBeVisible()
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toBeInViewport()
    await scan(page, info, 'expanded-data-notes')
    await page.keyboard.press('Enter')
    await expect(page.getByText(caveat, { exact: true })).toBeHidden()
    await page
        .getByRole('textbox', { name: 'Your question' })
        .fill('Next question')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(2)
    await expect(summary).toHaveCount(1)
    await expect(page.getByText(caveat, { exact: true })).toHaveCount(1)
    await expect(page.getByRole('note')).toHaveCount(2)
    await scan(page, info, 'collapsed-data-notes')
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
    await expect(questionCopy).toHaveText('Copied')
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
        initialQuestion,
    )
    const answerCopy = page.getByRole('button', { name: 'Copy answer' })
    await answerCopy.focus()
    await page.keyboard.press('Enter')
    await expect(answerCopy).toHaveText('Copied')
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
        answer,
    )
    await scan(page, info, 'copied')
    await expect(answerCopy).toHaveText('Copy')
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
    const composer = page.locator('form [data-slot="input-group"]')
    const composerBackground = await composer.evaluate(
        (element) => getComputedStyle(element).backgroundColor,
    )
    await expect(selector).toHaveCSS('background-color', composerBackground)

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
            width: Math.round(button.width),
        }
    }
    const initial = await horizontalEdges()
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
    await reset.click()
    await expect(slider).toHaveAttribute('aria-valuetext', 'Low')
    await expect(selector).toHaveAccessibleName(
        'Model: Gemini 3.5 Flash-Lite · Low',
    )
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
