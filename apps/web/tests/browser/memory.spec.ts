import { test, expect, renderedAnswer, calls } from './fixtures'

test('memory survives refresh, replays a lost response, and resets explicitly', async ({
    page,
    request,
}) => {
    expect(
        (
            await request.post('/__fixture/reset', {
                data: { mode: 'success', memory: true },
            })
        ).ok(),
    ).toBe(true)
    await page.goto('/')
    await expect(page.getByRole('button', { name: 'Reset chat' })).toBeVisible()
    let dropped = false
    const submissions: string[] = []
    await page.route('**/api/chat', async (route) => {
        const payload: unknown = route.request().postDataJSON()
        if (
            typeof payload !== 'object' ||
            payload === null ||
            !('submission_id' in payload)
        )
            throw new Error('Missing submission')
        submissions.push(String(payload.submission_id))
        const response = await route.fetch()
        if (!dropped) {
            dropped = true
            await route.abort('failed')
        } else await route.fulfill({ response })
    })
    await page
        .getByRole('textbox', { name: 'Your question' })
        .fill('Describe game')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('alert')).toBeVisible()
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )
    expect(submissions).toHaveLength(2)
    expect(submissions[0]).toBe(submissions[1])
    expect(await calls(request)).toEqual(['Describe game'])
    await page.reload()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveText(
        renderedAnswer,
    )
    await expect(page.getByText('Describe game', { exact: true })).toHaveCount(
        1,
    )
    await page.getByRole('button', { name: 'Reset chat' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Reset chat' })).toBeEnabled()
    await expect(
        page.getByRole('textbox', { name: 'Your question' }),
    ).toBeFocused()
})

test('restart loss offers a new chat without replaying the old text', async ({
    page,
    request,
}) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'success', memory: true },
    })
    await page.goto('/')
    await expect(page.getByRole('button', { name: 'Reset chat' })).toBeVisible()
    await page
        .getByRole('textbox', { name: 'Your question' })
        .fill('Old question')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible()
    await request.post('/__fixture/reset', {
        data: { mode: 'success', memory: true },
    })
    await page.reload()
    await page.getByRole('button', { name: 'Start a new chat' }).click()
    await expect(page.getByRole('button', { name: 'Reset chat' })).toBeVisible()
    expect(await calls(request)).toEqual([])
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(0)
})
