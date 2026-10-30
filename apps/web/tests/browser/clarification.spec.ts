import { test, expect, scan } from './fixtures'
import type { Page } from '@playwright/test'

async function begin(page: Page) {
    await page.goto('/')
    await page
        .getByRole('textbox', { name: 'Your question' })
        .fill('Compare games')
    await page.getByRole('button', { name: 'Ask Lootern' }).click()
    await expect(
        page.getByRole('group', { name: 'Which platform?' }),
    ).toBeVisible()
}
async function fill(page: Page) {
    await page.getByRole('radio', { name: 'Linux' }).focus()
    await page.keyboard.press('Space')
    await page.getByRole('button', { name: 'Next' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('group', { name: 'Which tags?' })).toBeFocused()
    await page.getByRole('checkbox', { name: 'Adventure' }).check()
    await page.getByRole('checkbox', { name: 'Action' }).check()
    await page.getByRole('button', { name: 'Next' }).click()
    await page.getByRole('textbox', { name: 'Any details?' }).fill('short')
    await page.getByRole('button', { name: 'Next' }).click()
    await page.getByRole('button', { name: 'Skip' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(0)
    await expect(
        page.getByRole('button', { name: 'Submit answers' }),
    ).toBeVisible()
}

test('questionnaire keyboard, validation, refresh, explicit skip, completion and table rendering', async ({
    page,
    request,
}, info) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification', memory: true },
    })
    await begin(page)
    await expect(page.getByText('Compare games', { exact: true })).toHaveCount(
        1,
    )
    await expect(page.getByRole('table')).toHaveCount(0)
    await page.getByRole('button', { name: 'Next' }).click()
    await expect(page.getByRole('alert')).toContainText('required')
    await scan(page, info, 'clarification-error')
    await page.reload()
    await expect(page.getByRole('radio', { name: 'Linux' })).toBeVisible()
    await fill(page)
    await scan(page, info, 'clarification-filled')
    await page.getByRole('button', { name: 'Submit answers' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('article', { name: 'Answer' })).toContainText(
        'original comparison',
    )
    await expect(
        page.getByRole('table', { name: 'Selected games' }),
    ).toBeVisible()
    await expect(page.getByText('Fixture game', { exact: true })).toBeVisible()
    await expect(
        page.getByRole('region', { name: 'Submitted clarification answers' }),
    ).toContainText('Skipped')
    await expect(page.getByRole('radio')).toHaveCount(0)
    await page.reload()
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(1)
    await expect(
        page.getByRole('region', { name: 'Submitted clarification answers' }),
    ).toContainText('Adventure, Action')
    await scan(page, info, 'clarification-complete')
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
    ).toBe(true)
})

test('accepted answers survive admission rejection and refresh, then identical retry dispatches once', async ({
    page,
    request,
}) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification', memory: true },
    })
    await begin(page)
    await fill(page)
    await request.post('/__fixture/hold')
    const bodies: string[] = []
    page.on('request', (r) => {
        if (r.url().endsWith('/clarification/answers'))
            bodies.push(r.postData()!)
    })
    await page.getByRole('button', { name: 'Submit answers' }).click()
    await expect(
        page.getByText('Answers accepted. Waiting to continue your request.'),
    ).toBeVisible()
    await expect(
        page.getByRole('region', { name: 'Submitted clarification answers' }),
    ).toContainText('Skipped')
    await expect(page.getByRole('radio')).toHaveCount(0)
    await request.post('/__fixture/unhold')
    await page.reload()
    await expect(page.getByRole('article', { name: 'Answer' })).toContainText(
        'original comparison',
        { timeout: 15000 },
    )
    expect(bodies).toHaveLength(2)
    expect(bodies[1]).toBe(bodies[0])
    await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(1)
    await expect(page.getByText('Compare games', { exact: true })).toHaveCount(
        1,
    )
})

test('lost completion response reconciles the final text/table without resubmitting answers', async ({
    page,
    request,
}) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification', memory: true },
    })
    await begin(page)
    await fill(page)
    let posts = 0
    await page.route('**/clarification/answers', async (route) => {
        posts++
        await route.fetch()
        await route.abort('failed')
    })
    await page.getByRole('button', { name: 'Submit answers' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toContainText(
        'original comparison',
    )
    await expect(
        page.getByRole('table', { name: 'Selected games' }),
    ).toBeVisible()
    expect(posts).toBe(1)
})

test('cancellation and reset invalidate questionnaires and continuation failure is visible', async ({
    page,
    request,
}) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification', memory: true },
    })
    await begin(page)
    await page.getByRole('button', { name: 'Cancel request' }).click()
    await expect(
        page.getByText(
            'Request cancelled. Your completed conversation is preserved.',
        ),
    ).toBeVisible()
    await expect(page.getByRole('radio')).toHaveCount(0)
    await page.getByRole('button', { name: 'Reset chat' }).click()
    await expect(page.getByText('Compare games', { exact: true })).toHaveCount(
        0,
    )
    await expect(page.getByRole('radio')).toHaveCount(0)
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification-failure', memory: true },
    })
    await page.evaluate(() => sessionStorage.clear())
    await begin(page)
    await fill(page)
    await page.getByRole('button', { name: 'Submit answers' }).click()
    await expect(
        page.getByText('The continuation failed. Send your request again.'),
    ).toBeVisible()
    await expect(page.getByRole('radio')).toHaveCount(0)
    await expect(page.getByRole('table')).toHaveCount(0)
})
