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
