import { test, expect, expectDraft, calls, scan } from './fixtures'

test('real worker checks English with emoji offsets, corrects once, and supports undo/redo', async ({
    page,
    request,
}, info) => {
    const violations: string[] = [],
        assets: string[] = []

    page.on('console', (message) => {
        if (message.text().includes('Content Security Policy'))
            violations.push(message.text())
    })
    page.on('response', (response) => {
        if (response.url().includes('/grammar/')) assets.push(response.url())
    })
    await page.goto('/')
    await expect(
        page.getByRole('checkbox', { name: 'Check grammar' }),
    ).toHaveCount(0)
    const field = page.getByRole('textbox', { name: 'Your question' })
    await field.fill('😀 This is a sentnce.')

    const review = page.getByRole('button', {
        name: 'Grammar 1',
        exact: true,
    })

    await expect(review).toBeVisible({ timeout: 15_000 })
    await expect(review.locator('[data-symbol="spellcheck"]')).toBeVisible()
    const model = page.getByRole('button', { name: /^Model:/ })

    const [reviewBox, modelBox] = await Promise.all([
        review.boundingBox(),
        model.boundingBox(),
    ])

    expect(reviewBox!.y).toBeCloseTo(modelBox!.y)
    expect(modelBox!.x).toBeGreaterThanOrEqual(reviewBox!.x + reviewBox!.width)

    const panel = page.getByRole('region', { name: 'Grammar review' })

    const toggleReview = () =>
        info.project.name === 'narrow' ? review.tap() : review.click()

    await expect(review).toHaveAttribute('aria-expanded', 'false')
    await toggleReview()
    await expect(panel).toBeFocused()
    await expect(review).toHaveAttribute('aria-expanded', 'true')
    await toggleReview()
    await expect(panel).toHaveCount(0)
    await expect(review).toHaveAttribute('aria-expanded', 'false')
    await toggleReview()
    await expect(panel).toBeFocused()
    await expect(page.locator('[data-grammar-message]')).toContainText(
        'sentnce',
    )
    await expect(panel.locator('header')).toHaveCSS('margin-bottom', '8px')
    await expect(
        panel.getByRole('button', { name: 'Close grammar review' }),
    ).toHaveCSS('border-radius', '50%')
    const suggestions = panel.locator('[data-grammar-actions="suggestions"]')
    const management = panel.locator('[data-grammar-actions="management"]')

    const correction = suggestions.getByRole('button', {
        name: 'sentence',
        exact: true,
    })

    await expect(correction).toBeVisible()
    await expect(
        management.getByRole('button', { name: 'Ignore' }),
    ).toBeVisible()
    await expect(
        management.getByRole('button', { name: 'Add to dictionary' }),
    ).toBeVisible()
    expect((await management.boundingBox())!.y).toBeGreaterThan(
        (await suggestions.boundingBox())!.y,
    )
    const box = await field.boundingBox()
    await scan(page, info, 'grammar-review')
    await correction.click()
    await expectDraft(field, '😀 This is a sentence.')
    await field.focus()
    await page.keyboard.press('ControlOrMeta+z')
    await expectDraft(field, '😀 This is a sentnce.')
    await page.keyboard.press('ControlOrMeta+Shift+z')
    await expectDraft(field, '😀 This is a sentence.')
    expect((await field.boundingBox())?.height).toBe(box?.height)
    await page
        .getByRole('button', { name: 'Close grammar review', exact: true })
        .click()
    await expect(field).toBeFocused()
    expect(violations).toEqual([])
    expect(assets.some((url) => url.endsWith('.wasm'))).toBe(true)
    expect(assets.some((url) => /harper\.worker-.*\.js$/.test(url))).toBe(true)
    expect(await calls(request)).toEqual([])
})

test('dictionary and contextual Ignore preserve the draft, survive restart, and reset on reload', async ({
    page,
}, info) => {
    await page.goto('/__fixture/editor')
    const editor = page.locator('.text-input').first()
    const field = editor.getByRole('textbox', { name: 'Example input' })
    const draft = 'This is a sentnce. Another sentnce.'
    await field.fill(draft)
    await expect(
        editor.getByRole('button', { name: /^Grammar [1-9]/ }),
    ).toBeVisible({ timeout: 15_000 })
    await editor.getByRole('button', { name: /^Grammar/ }).click()
    await editor
        .getByRole('button', { name: /Add to dictionary/ })
        .first()
        .click()
    await expect(
        editor.getByRole('button', { name: 'Grammar 0', exact: true }),
    ).toBeVisible()
    await expectDraft(field, draft)
    await editor
        .getByRole('button', { name: 'Close grammar review', exact: true })
        .click()
    await editor.getByRole('checkbox', { name: 'Check grammar' }).uncheck()
    await editor.getByRole('checkbox', { name: 'Check grammar' }).check()
    await expect(editor.locator('[data-grammar-controls]')).toHaveAttribute(
        'data-grammar-state',
        'ready',
        { timeout: 15_000 },
    )
    await expect(
        editor.getByRole('button', { name: 'Grammar 0', exact: true }),
    ).toBeVisible()
    await field.fill('This is an sentence.')
    await expect(
        editor.getByRole('button', { name: /^Grammar [1-9]/ }),
    ).toBeVisible()
    await editor.getByRole('button', { name: /^Grammar/ }).click()
    await expect(
        editor.getByRole('button', { name: /Add to dictionary/ }),
    ).toHaveCount(0)
    await editor
        .getByRole('button', { name: /^Ignore$/ })
        .first()
        .click()
    await expect(
        editor.getByRole('button', { name: 'Grammar 0', exact: true }),
    ).toBeVisible()
    await expectDraft(field, 'This is an sentence.')
    await editor.getByRole('checkbox', { name: 'Check grammar' }).uncheck()
    await editor.getByRole('checkbox', { name: 'Check grammar' }).check()
    await expect(editor.locator('[data-grammar-controls]')).toHaveAttribute(
        'data-grammar-state',
        'ready',
        { timeout: 15_000 },
    )
    await expect(
        editor.getByRole('button', { name: 'Grammar 0', exact: true }),
    ).toBeVisible()
    await scan(page, info, 'ignored')
    await page.reload()
    await field.fill(draft)
    await expect(
        editor.getByRole('button', { name: /^Grammar [1-9]/ }),
    ).toBeVisible({ timeout: 15_000 })
})

test('failed worker and failed retry leave typing, sending, and history usable', async ({
    page,
    request,
}, info) => {
    await page.route('**/assets/grammar/harper.worker-*.js', (route) =>
        route.abort('failed'),
    )
    await page.goto('/')
    await expect(
        page.getByRole('button', { name: 'Grammar unavailable' }),
    ).toBeVisible({ timeout: 15_000 })
    const field = page.getByRole('textbox', { name: 'Your question' })
    await field.fill('A valid question')
    await page.getByRole('button', { name: 'Retry', exact: true }).click()
    await expect(
        page.getByRole('button', { name: 'Grammar unavailable' }),
    ).toBeVisible()
    await scan(page, info, 'grammar-unavailable')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible()
    await expectDraft(field, '')
    await field.focus()
    await page.keyboard.press('ControlOrMeta+z')
    await expectDraft(field, '')
    expect(await calls(request)).toEqual(['A valid question'])
})

test('matches composer height caps and UTF-16 paste limits, including replacement at the limit', async ({
    page,
}) => {
    await page.goto('/')
    const field = page.getByRole('textbox', { name: 'Your question' })
    const scroller = page.locator('.cm-scroller')
    expect((await scroller.boundingBox())?.height).toBe(68)
    await field.fill('first line\nsecond line')
    expect((await scroller.boundingBox())?.height).toBe(68)
    await field.fill('first line\nsecond line\nthird line')
    expect((await scroller.boundingBox())?.height).toBe(94)
    await field.fill('line\n'.repeat(30))
    expect((await scroller.boundingBox())?.height).toBe(144)

    const fade = (edge: 't' | 'b') =>
        scroller.evaluate(
            (element, side) =>
                getComputedStyle(element).getPropertyValue(
                    `--scroll-fade-${side}`,
                ),
            edge,
        )

    await scroller.evaluate((element) => {
        element.scrollTop = 0
    })
    await expect.poll(() => fade('t')).toBe('0px')
    await expect.poll(() => fade('b')).toBe('12px')
    await scroller.evaluate((element) => {
        element.scrollTop = element.scrollHeight
    })
    await expect.poll(() => fade('t')).toBe('12px')
    await expect.poll(() => fade('b')).toBe('0px')
    await field.fill('x'.repeat(3999))
    await field.press('ControlOrMeta+End')
    await page.keyboard.insertText('😀Z')
    await expectDraft(field, 'x'.repeat(3999))
    await field.fill('x'.repeat(4000))
    await field.press('ControlOrMeta+End')
    await page.keyboard.press('Shift+ArrowLeft')
    await page.keyboard.insertText('YZ')
    await expectDraft(field, 'x'.repeat(3999) + 'Y')
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
        ),
    ).toBe(true)
})

test('keyboard-only review actions do not submit chat and Escape restores editing focus', async ({
    page,
    request,
}) => {
    await page.goto('/')
    const field = page.getByRole('textbox', { name: 'Your question' })
    await field.fill('This is a sentnce.')
    await expect(
        page.getByRole('button', { name: 'Grammar 1', exact: true }),
    ).toBeVisible({ timeout: 15_000 })
    await field.focus()
    await page.keyboard.press('ControlOrMeta+Shift+m')
    await expect(
        page.getByRole('region', { name: 'Grammar review' }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', { name: 'Close grammar review' }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        page.getByRole('button', {
            name: 'sentence',
            exact: true,
        }),
    ).toBeFocused()
    await page.keyboard.press('Space')
    await expectDraft(field, 'This is a sentence.')
    await page.getByRole('region', { name: 'Grammar review' }).focus()
    await page.keyboard.press('Escape')
    await expect(field).toBeFocused()
    expect(await calls(request)).toEqual([])
})

test('synthetic paste and drop remain literal and clip only inserted UTF-16 text', async ({
    page,
}) => {
    await page.goto('/')
    const field = page.getByRole('textbox', { name: 'Your question' })
    await field.fill('x'.repeat(3998))
    await field.press('ControlOrMeta+End')
    await field.evaluate((element) => {
        const clipboardData = new DataTransfer()
        clipboardData.setData('text/plain', '😀XYZ')
        element.dispatchEvent(
            new ClipboardEvent('paste', {
                bubbles: true,
                cancelable: true,
                clipboardData,
            }),
        )
    })
    await expectDraft(field, 'x'.repeat(3998) + '😀')
    await field.fill('')
    await expectDraft(field, '')
    const literal = '<script>window.executed = true</script>\nSecond line'
    await field.evaluate((element, text) => {
        const dataTransfer = new DataTransfer()
        dataTransfer.setData('text/plain', text)
        dataTransfer.setData('text/html', '<b>HTML clipboard</b>')
        const bounds = element.getBoundingClientRect()
        element.dispatchEvent(
            new DragEvent('drop', {
                bubbles: true,
                cancelable: true,
                dataTransfer,
                clientX: bounds.left + 20,
                clientY: bounds.top + 20,
            }),
        )
    }, literal)
    await expectDraft(field, literal)
    await expect(field.locator('script, b')).toHaveCount(0)
})
