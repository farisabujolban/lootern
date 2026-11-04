import { test, expect, expectDraft, scan } from './fixtures'

test('code mode never starts Harper and a failed configured language preserves editing', async ({
    page,
}) => {
    const workers: string[] = []
    page.on('worker', (worker) => workers.push(worker.url()))
    // The second generic input owns one worker; code mode must own none.
    await page.goto('/__fixture/editor?mode=code')
    const field = page.getByRole('textbox', { name: 'Example input' })
    await field.fill('const sentnce = "sentnce";')
    await expect(field.locator('span')).not.toHaveCount(0)
    await expect(page.getByRole('button', { name: /^Grammar/ })).toHaveCount(1)
    await expect.poll(() => workers.length).toBe(1)
    await page
        .getByRole('combobox', { name: 'Editor mode' })
        .selectOption('failed')
    await field.press('ControlOrMeta+End')
    await page.keyboard.press('Enter')
    await page.keyboard.type('literal')
    await expectDraft(field, 'const sentnce = "sentnce";\nliteral')
    expect(workers).toHaveLength(1)
    await page
        .getByRole('combobox', { name: 'Editor mode' })
        .selectOption('plain')
    await expect.poll(() => workers.length).toBe(2)
    await field.focus()
    await page.keyboard.press('ControlOrMeta+z')
    await expectDraft(field, 'const sentnce = "sentnce";')
})

test('Markdown checks prose around configured and unknown fenced code and keeps source literal', async ({
    page,
}) => {
    await page.goto('/__fixture/editor?mode=markdown')
    const field = page.getByRole('textbox', { name: 'Example input' })

    const source =
        '😀 A sentnce.\n\n```js\nconst sentnce = 1;\n```\n\nAnother sentnce.\n\n~~~unknown\nsentnce\n~~~\n\nFinal sentnce. Inline `sentnce`.'

    await field.fill(source)
    await expect(
        field
            .locator('.cm-line')
            .filter({ hasText: 'const sentnce = 1;' })
            .locator('span'),
    ).not.toHaveCount(0)
    await expect(
        page.getByRole('button', { name: 'Grammar (3)', exact: true }),
    ).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: 'Grammar (3)', exact: true }).click()
    await expect(page.locator('[data-grammar-review] li')).toHaveCount(3)
    await page
        .getByRole('button', { name: /Replace with.*sentence/ })
        .first()
        .click()
    await expectDraft(field, source.replace('A sentnce', 'A sentence'))
    await page
        .getByRole('button', { name: 'Close grammar review', exact: true })
        .click()
    await page
        .getByRole('combobox', { name: 'Editor mode' })
        .selectOption('code')
    await expect(page.locator('.cm-lintRange')).toHaveCount(0)
    await field.focus()
    await page.keyboard.press('ControlOrMeta+z')
    await expectDraft(field, source)
    await page.getByRole('button', { name: 'Clear externally' }).click()
    await field.focus()
    await page.keyboard.press('ControlOrMeta+z')
    await expectDraft(field, '')
})

test('added words are isolated between two reusable inputs', async ({
    page,
}) => {
    await page.goto('/__fixture/editor')
    const fields = page.getByRole('textbox')
    await fields.nth(0).fill('This is a sentnce.')
    await fields.nth(1).fill('This is a sentnce.')
    await expect(
        page.getByRole('button', { name: 'Grammar (1)', exact: true }),
    ).toHaveCount(2, { timeout: 15_000 })
    await page
        .getByRole('button', { name: 'Grammar (1)', exact: true })
        .first()
        .click()
    await page.getByRole('button', { name: /Add to dictionary/ }).click()
    await expect(
        page.getByRole('button', { name: 'Grammar (1)', exact: true }),
    ).toHaveCount(1)
    await expectDraft(fields.nth(0), 'This is a sentnce.')
    await expectDraft(fields.nth(1), 'This is a sentnce.')
})

test('configured syntax colors remain readable in code and Markdown source', async ({
    page,
}, info) => {
    await page.goto('/__fixture/editor?mode=code')
    const field = page.getByRole('textbox', { name: 'Example input' })
    await field.fill('const answer = "value"; // comment\n42;')
    await expect(field.locator('span')).not.toHaveCount(0)
    await scan(page, info, 'code-highlight')
    await page
        .getByRole('combobox', { name: 'Editor mode' })
        .selectOption('markdown')
    await field.fill(
        '# Heading\n\n```js\nconst answer = "value"; // comment\n```',
    )
    await scan(page, info, 'markdown-highlight')
})
