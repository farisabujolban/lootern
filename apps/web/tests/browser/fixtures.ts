import { z } from 'zod'
import AxeBuilder from '@axe-core/playwright'
import { test as base, expect } from '@playwright/test'
import type {
    APIRequestContext,
    Page,
    TestInfo,
    Locator,
} from '@playwright/test'

export const initialQuestion = 'What tables and columns are available?'

export const answer =
    'Synthetic schema: **game** <script>literal text</script>.'

export const renderedAnswer =
    'Synthetic schema: game <script>literal text</script>.'

export const test = base.extend<{ externalRequests: string[] }>({
    externalRequests: [
        async ({ context, baseURL, request }, runFixture) => {
            const external: string[] = []
            await context.route('**/*', async (route) => {
                if (new URL(route.request().url()).origin !== baseURL) {
                    external.push(route.request().url())
                    await route.abort('blockedbyclient')
                } else {
                    await route.fallback()
                }
            })
            await scenario(request, 'success')
            await runFixture(external)
            expect(external, 'Unexpected external browser requests').toEqual([])
        },
        { auto: true },
    ],
})

export async function enableResetChatButton(page: Page) {
    await page.route('**/', async (route) => {
        const response = await route.fetch()

        const body = (await response.text()).replace(
            /<meta name="lootern-show-reset-chat-button"[^>]*>/,
            '<meta name="lootern-show-reset-chat-button" content="true">',
        )

        await route.fulfill({ response, body })
    })
}

export async function scenario(
    request: APIRequestContext,
    mode: 'success' | 'pending' | 'error-once' | 'long' | 'tables',
) {
    const response = await request.post('/__fixture/reset', { data: { mode } })
    expect(response.ok()).toBe(true)
}

export async function calls(request: APIRequestContext) {
    const response = await request.get('/__fixture/state')
    expect(response.ok()).toBe(true)

    const state = z
        .object({ calls: z.array(z.string()) })
        .parse(await response.json())

    return state.calls
}

export async function scan(page: Page, info: TestInfo, name: string) {
    const results = await new AxeBuilder({ page }).analyze()
    await info.attach(`axe-${name}`, {
        body: JSON.stringify(results, null, 2),
        contentType: 'application/json',
    })
    expect(results.violations, `axe violations in ${name}`).toEqual([])
}

export { expect }

export async function expectDraft(field: Locator, value: string) {
    await expect
        .poll(() =>
            field.evaluate((node) => {
                const copy = node.cloneNode(true)

                if (!(copy instanceof HTMLElement))
                    throw new Error('Expected an editor element')
                copy.querySelectorAll('.cm-placeholder').forEach((item) =>
                    item.remove(),
                )

                return [...copy.querySelectorAll('.cm-line')]
                    .map((line) => line.textContent ?? '')
                    .join('\n')
            }),
        )
        .toBe(value)
}
