import { test, expect, answer } from './fixtures'

test('CSP blocks injected scripts while the app and nonce-authorized styles work', async ({
    page,
}) => {
    const violations: string[] = []
    page.on('console', (message) => {
        if (message.text().includes('Content Security Policy')) {
            violations.push(message.text())
        }
    })
    await page.goto('/')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(
        page.getByRole('region', { name: 'Schema answer' }),
    ).toHaveText(answer)
    const style = page.locator('style[nonce]')
    await expect(style).toHaveCount(1)
    expect(
        await style.evaluate(
            (element) => (element as HTMLStyleElement).sheet !== null,
        ),
    ).toBe(true)
    expect(violations).toEqual([])

    await page.evaluate(() => {
        const injected = document.createElement('script')
        injected.textContent =
            'document.documentElement.dataset.injected = "yes"'
        document.head.append(injected)
    })
    await expect.poll(() => violations.length).toBeGreaterThan(0)
    await expect(page.locator('html')).not.toHaveAttribute('data-injected')
})
