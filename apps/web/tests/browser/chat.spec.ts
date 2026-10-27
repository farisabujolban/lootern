import {
    test,
    expect,
    initialQuestion,
    answer,
    scenario,
    calls,
    scan,
} from './fixtures'

test('initial page has a prefilled question and makes no chat request', async ({
    page,
    request,
}, info) => {
    await page.goto('/')
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toHaveValue(initialQuestion)
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeEnabled()
    await expect(
        page.getByText('Explore the data available to Lootern.', {
            exact: false,
        }),
    ).toHaveCount(0)
    await expect(
        page.getByText('A first look inside', { exact: false }),
    ).toHaveCount(0)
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
        await expect(field).toHaveValue(initialQuestion)
        if (question !== initialQuestion) await field.fill(question)
        await page.getByRole('button', { name: 'Ask Lootern' }).click()
        await expect(
            page.getByRole('region', { name: 'Schema answer' }),
        ).toHaveText(answer)
        await expect(page.getByRole('note')).toContainText(
            'Schema inspection only',
        )
        const responseBox = await page.getByRole('note').boundingBox()
        const inputBox = await field.boundingBox()
        expect(responseBox).not.toBeNull()
        expect(inputBox).not.toBeNull()
        expect(responseBox!.y + responseBox!.height).toBeLessThan(inputBox!.y)
        await expect(field).toBeEnabled()
        await expect(
            page.getByRole('button', { name: 'Ask Lootern' }),
        ).toBeEnabled()
        expect(await calls(request)).toEqual([question])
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
        await expect(field).toHaveValue(value)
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
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    try {
        await expect(
            page.getByRole('textbox', { name: 'Your question' }),
        ).toBeDisabled()
        const send = page.getByRole('button', { name: 'Working…' })
        await expect(send).toBeDisabled()
        await expect(
            page.getByText('The agent is checking your question.'),
        ).toBeVisible()
        await page.keyboard.press('Enter')
        await scan(page, info, 'pending')
        expect(await calls(request)).toEqual([initialQuestion])
    } finally {
        expect((await request.post('/__fixture/release')).ok()).toBe(true)
        await expect(
            page.getByRole('heading', { name: 'Schema answer' }),
        ).toBeVisible()
    }
})

test('shows the API error, retains the question, and permits resubmission', async ({
    page,
    request,
}, info) => {
    await scenario(request, 'error-once')
    await page.goto('/')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('alert')).toContainText(
        'Synthetic service unavailable.',
    )
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toHaveValue(initialQuestion)
    await scan(page, info, 'error')
    // Keyboard focus can return to both controls after an error.
    await page.getByRole('textbox', { name: 'Your question' }).focus()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(
        page.getByRole('region', { name: 'Schema answer' }),
    ).toHaveText(answer)
    await expect(page.getByRole('alert')).toHaveCount(0)
    expect(await calls(request)).toEqual([initialQuestion, initialQuestion])
    await scan(page, info, 'recovered')
})

test('supports keyboard submission and native textarea newlines', async ({
    page,
    request,
}, info) => {
    await page.goto('/')
    await page.keyboard.press('Tab')
    await expect(page.getByRole('link', { name: 'lootern.' })).toBeFocused()
    await page.keyboard.press('Tab')
    const field = page.getByRole('textbox', { name: 'Your question' })
    await expect(field).toBeFocused()
    await field.fill('First line')
    await page.keyboard.press('End')
    await page.keyboard.press('Enter')
    await page.keyboard.type('Second line')
    await expect(field).toHaveValue('First line\nSecond line')
    expect(await calls(request)).toEqual([])
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: 'Ask Lootern' }),
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(
        page.getByRole('region', { name: 'Schema answer' }),
    ).toHaveText(answer)
    // Native disabled controls can lose focus while pending; verify recovery by Tab.
    await field.focus()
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
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    const region = page.getByRole('region', { name: 'Schema answer' })
    await expect(region).toContainText('Synthetic table 79:')
    await expect(page.getByRole('note')).toBeVisible()
    const viewport = region.locator('[data-slot="scroll-area-viewport"]')
    await page.getByRole('link', { name: 'lootern.' }).focus()
    await page.keyboard.press('Tab')
    await expect(viewport).toBeFocused()
    await page.keyboard.press('PageDown')
    await expect
        .poll(() => viewport.evaluate((node) => node.scrollTop))
        .toBeGreaterThan(0)
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toBeFocused()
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
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('alert')).toContainText('unexpected response')
    await expect(
        page.getByRole('heading', { name: 'Schema answer' }),
    ).toHaveCount(0)
})

test('browser-client network failure permits retry', async ({ page }) => {
    await page.route('**/api/chat', (route) => route.abort('failed'))
    await page.goto('/')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('alert')).toContainText(
        'You can send your question again.',
    )
    await page.unroute('**/api/chat')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(
        page.getByRole('region', { name: 'Schema answer' }),
    ).toHaveText(answer)
})
