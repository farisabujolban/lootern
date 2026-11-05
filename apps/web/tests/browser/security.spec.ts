import { test, expect, renderedAnswer, initialQuestion } from './fixtures'

test('CSP blocks injected scripts while the chat layout works', async ({
    page,
}) => {
    const violations: string[] = []
    page.on('console', (message) => {
        if (message.text().includes('Content Security Policy')) {
            violations.push(message.text())
        }
    })
    await page.goto('/')
    await page.getByRole('button', { name: initialQuestion }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )

    const viewport = page.getByRole('region', {
        name: 'Conversation',
        exact: true,
    })

    await expect(viewport).toHaveCSS('overflow-y', 'auto')
    await expect(page.getByRole('button', { name: 'Ask Lootern' })).toHaveCSS(
        'background-color',
        'rgb(251, 184, 40)',
    )

    const nonce = await page
        .locator('meta[name="csp-nonce"]')
        .getAttribute('content')

    const styleNonces = await page.locator('style').evaluateAll((styles) =>
        styles.map((style) => {
            if (!(style instanceof HTMLStyleElement))
                throw new Error('Expected a style element')

            return style.nonce
        }),
    )

    expect(styleNonces.length).toBeGreaterThan(0)
    expect(styleNonces.every((styleNonce) => styleNonce === nonce)).toBe(true)
    expect(violations).toEqual([])
    await page.route('**/__fixture/csp-eval.js', (route) =>
        route.fulfill({
            contentType: 'application/javascript',
            body: `try { eval('document.documentElement.dataset.evaluated = "yes"'); document.documentElement.dataset.evalResult = 'allowed' } catch { document.documentElement.dataset.evalResult = 'blocked' }`,
        }),
    )
    await page.evaluate(() => {
        const probe = document.createElement('script')
        probe.src = '/__fixture/csp-eval.js'
        document.head.append(probe)
    })
    await expect(page.locator('html')).toHaveAttribute(
        'data-eval-result',
        'blocked',
    )
    await expect(page.locator('html')).not.toHaveAttribute('data-evaluated')

    await page.evaluate(() => {
        const injected = document.createElement('script')
        injected.textContent =
            'document.documentElement.dataset.injected = "yes"'
        document.head.append(injected)
    })
    await expect.poll(() => violations.length).toBeGreaterThan(0)
    await expect(page.locator('html')).not.toHaveAttribute('data-injected')
})
