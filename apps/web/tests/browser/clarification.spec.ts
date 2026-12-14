import {
    test,
    expect,
    expectDraft,
    scan,
    enableResetChatButton,
} from './fixtures'
import type { Page } from '@playwright/test'
import { z } from 'zod'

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

for (const key of ['ArrowDown', 'ArrowUp']) {
    test(`${key} moves focus from a freeform question into its visible answer editor`, async ({
        page,
        request,
    }) => {
        await request.post('/__fixture/reset', {
            data: { mode: 'clarification', memory: true },
        })
        await begin(page)
        await page.getByRole('radio', { name: 'Linux' }).check()
        await page.getByRole('button', { name: 'Next' }).click()
        await page.getByRole('checkbox', { name: 'Adventure' }).check()
        await page.getByRole('checkbox', { name: 'Action' }).check()
        await page.getByRole('button', { name: 'Next' }).click()

        const required = page.getByRole('textbox', { name: 'Any details?' })
        await expect(
            page.getByRole('group', { name: 'Any details?' }),
        ).toBeFocused()
        await page.keyboard.press(key)
        await expect(required).toBeFocused()
        await page.keyboard.insertText('short')
        await expectDraft(required, 'short')
        await page.getByRole('button', { name: 'Next' }).click()

        const optional = page.getByRole('textbox', {
            name: 'Any constraints?',
        })

        await expect(
            page.getByRole('group', { name: 'Any constraints?' }),
        ).toBeFocused()
        await page.keyboard.press(key)
        await expect(optional).toBeFocused()
        await page.keyboard.insertText('One\nTwo')
        await expectDraft(optional, 'One\nTwo')
        // Once inside the editor, arrows stay with its own cursor navigation.
        await optional.press('ArrowUp')
        await optional.press('ArrowDown')
        await expect(optional).toBeFocused()
        await expect(
            page.getByRole('group', { name: 'Any constraints?' }),
        ).toBeVisible()
        await expect(page.getByRole('article', { name: 'Answer' })).toHaveCount(
            0,
        )
    })
}

test('freeform Harper review saves corrections, restores drafts, and never submits or navigates through editor keys', async ({
    page,
    request,
}, info) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification', memory: true },
    })
    const posts: string[] = []
    page.on('request', (r) => {
        if (r.url().endsWith('/clarification/answers'))
            posts.push(r.postData()!)
    })
    await begin(page)
    await fill(page)
    const card = page.getByRole('region', { name: 'Clarification questions' })
    expect(await card.getByRole('button', { name: /^Model:/ }).count()).toBe(0)
    expect(
        await card.getByRole('button', { name: 'Ask Lootern' }).count(),
    ).toBe(0)
    const field = card.getByRole('textbox', { name: 'Any constraints?' })
    await field.fill('😀 This is a sentnce.')
    await field.press('End')
    await page.keyboard.press('Enter')
    await page.keyboard.insertText('More')
    await expectDraft(field, '😀 This is a sentnce.\nMore')
    await field.press('ControlOrMeta+Enter')
    await field.press('Shift+Enter')
    await expectDraft(field, '😀 This is a sentnce.\nMore\n')

    const grammar = card.getByRole('button', {
        name: 'Grammar 1',
        exact: true,
    })

    await expect(grammar).toBeVisible({ timeout: 15_000 })
    await field.press('Tab')
    await expect(grammar).toBeFocused()
    await grammar.press('ArrowLeft')
    await expect(
        card.getByRole('group', { name: 'Any constraints?' }),
    ).toBeVisible()
    await grammar.press('ControlOrMeta+Enter')
    await expect(
        card.getByRole('group', { name: 'Any constraints?' }),
    ).toBeVisible()
    await grammar.press('Enter')
    const review = card.getByRole('region', { name: 'Grammar review' })
    await expect(review).toBeFocused()
    await expect(review.locator('[data-grammar-message]')).toContainText(
        'sentnce',
    )
    await scan(page, info, 'clarification-grammar-review')
    await page.keyboard.press('Tab')
    await expect(
        review.getByRole('button', { name: 'Close grammar review' }),
    ).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(
        review.getByRole('button', {
            name: 'sentence',
            exact: true,
        }),
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expectDraft(field, '😀 This is a sentence.\nMore\n')
    await review.press('Escape')
    await expect(field).toBeFocused()
    await field.press('ControlOrMeta+z')
    await expectDraft(field, '😀 This is a sentnce.\nMore\n')
    await field.press('ControlOrMeta+Shift+z')
    await expectDraft(field, '😀 This is a sentence.\nMore\n')
    expect(posts).toEqual([])
    await expect(card.getByRole('progressbar')).toHaveAttribute(
        'aria-valuenow',
        '4',
    )
    await page.reload()
    await fill(page)
    await expectDraft(field, '') // fill explicitly skips the restored optional answer.
    await field.fill('This is a sentnce.')
    await expect(grammar).toBeVisible({ timeout: 15_000 })
    await field.press('ControlOrMeta+Shift+m')
    await review.getByRole('button', { name: 'sentence', exact: true }).click()
    await review.getByRole('button', { name: 'Close grammar review' }).click()
    await page.reload()

    // Navigate back to the restored answer without editing or skipping it.
    for (let i = 0; i < 3; i++)
        await card.getByRole('button', { name: 'Next', exact: true }).click()
    await expectDraft(field, 'This is a sentence.')
    expect(posts).toEqual([])
    await card.getByRole('button', { name: 'Submit answers' }).click()
    await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible()
    expect(posts).toHaveLength(1)
    expect(
        z.object({ answers: z.array(z.json()) }).parse(JSON.parse(posts[0]))
            .answers,
    ).toContainEqual({
        question_id: 'optional',
        choice_ids: [],
        skipped: false,
        text: 'This is a sentence.',
    })
})

test('freeform limits, validation focus, and disabled editor/grammar controls survive submission', async ({
    page,
    request,
}, info) => {
    await request.post('/__fixture/reset', {
        data: { mode: 'clarification', memory: true },
    })
    await begin(page)
    await fill(page)
    const card = page.getByRole('region', { name: 'Clarification questions' })
    await card.getByRole('button', { name: 'Previous' }).click()
    const field = card.getByRole('textbox', { name: 'Any details?' })
    await field.fill('')
    await card.getByRole('button', { name: 'Next' }).click()
    await expect(field).toBeFocused()
    await expect(field).toHaveAttribute('aria-invalid', 'true')
    await expect(field).toHaveAccessibleDescription(/Enter an answer/)
    await scan(page, info, 'clarification-freeform-error')
    await field.fill('😀'.repeat(11))
    await expectDraft(field, '😀'.repeat(10))
    await expect(field).toHaveAttribute('aria-invalid', 'false')
    await field.press('ControlOrMeta+End')
    await page.keyboard.insertText('X')
    await expectDraft(field, '😀'.repeat(10))
    await card.getByRole('button', { name: 'Next' }).click()
    const optional = card.getByRole('textbox', { name: 'Any constraints?' })
    await optional.fill('This is a sentnce.')
    await expect(
        card.getByRole('button', { name: 'Grammar 1', exact: true }),
    ).toBeVisible({ timeout: 15_000 })
    await card.getByRole('button', { name: 'Grammar 1', exact: true }).click()
    const review = card.getByRole('region', { name: 'Grammar review' })
    let release!: () => void

    const gate = new Promise<void>((resolve) => {
        release = resolve
    })

    await page.route('**/clarification/answers', async (route) => {
        await gate
        await route.continue()
    })

    try {
        await card.getByRole('button', { name: 'Submit answers' }).click()
        await expect(optional).toHaveAttribute('contenteditable', 'false')
        await expect(optional).toHaveAttribute('aria-disabled', 'true')
        await expect(
            card.getByRole('button', { name: /^Grammar \d/ }),
        ).toBeDisabled()
        await expect(review).toBeHidden()
        await expect(
            card.getByRole('button', { name: 'Submit answers' }),
        ).toBeDisabled()
        await scan(page, info, 'clarification-freeform-disabled')
    } finally {
        release()
    }

    await expect(page.getByRole('article', { name: 'Answer' })).toBeVisible()
})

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
    await enableResetChatButton(page)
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
