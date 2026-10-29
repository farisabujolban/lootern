import { test, expect, scan } from './fixtures'

test('fixed text and tables survive refresh, sort and paginate locally with keyboard controls', async ({
    page,
    request,
}, info) => {
    await request.post('/__fixture/reset', {
        data: { memory: true, mode: 'tables' },
    })
    await page.goto('/')
    await page
        .getByRole('button', { name: 'What tables and columns are available?' })
        .click()
    await expect(
        page.getByText(
            'These supplied results include numeric values and unknowns.',
        ),
    ).toBeVisible()
    await expect(
        page.getByRole('button', { name: 'Display table · Completed' }),
    ).toHaveCount(2)
    const table = page.getByRole('region', {
        name: 'Stored query rows',
        exact: true,
    })
    await expect(table.getByRole('table')).toBeVisible()
    await expect(
        table.getByRole('cell', {
            name: '<img src=x onerror="alert(1)">',
            exact: true,
        }),
    ).toBeVisible()
    await expect(
        table.getByRole('cell', { name: 'Unknown', exact: true }),
    ).toBeVisible()
    await expect(table.getByRole('note')).toContainText(
        'truncated by the server',
    )
    await expect(
        page.getByRole('region', { name: 'Empty query rows', exact: true }),
    ).toContainText('No results.')
    await expect(table.getByText('Page 1 of 2')).toBeVisible()
    const sort = table.getByRole('button', { name: 'Sort Value, column 2' })
    await sort.focus()
    await page.keyboard.press('Enter')
    await expect(table.locator('tbody tr').first()).toContainText('Game 9')
    await expect(table.getByRole('columnheader').nth(1)).toHaveAttribute(
        'aria-sort',
        'ascending',
    )
    const next = table.getByRole('button', { name: 'Next', exact: true })
    await next.focus()
    await page.keyboard.press('Enter')
    await expect(table.getByText('Page 2 of 2')).toBeVisible()
    await expect(table.locator('tbody tr')).toHaveCount(2)
    await expect(next).toBeDisabled()
    await expect(
        table.getByRole('cell', { name: '100', exact: true }),
    ).toBeVisible()
    const scroll = table.getByRole('region', {
        name: 'Stored query rows scroll area',
    })
    await scroll.focus()
    await expect(scroll).toBeFocused()
    await page.keyboard.press('ArrowRight')
    if (info.project.name === 'narrow') {
        expect(
            await scroll.evaluate(
                (node) => node.scrollWidth > node.clientWidth,
            ),
        ).toBe(true)
        await expect
            .poll(() => scroll.evaluate((node) => node.scrollLeft))
            .toBeGreaterThan(0)
    }
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
        ),
    ).toBe(true)
    expect(await table.locator('script, img').count()).toBe(0)
    await scan(page, info, 'query-tables')
    await page.screenshot({
        path: info.outputPath('tables.png'),
        fullPage: true,
    })
    await page.reload()
    await expect(
        page.getByText(
            'These supplied results include numeric values and unknowns.',
        ),
    ).toBeVisible()
    await expect(table.getByText('Page 1 of 2')).toBeVisible()
    const state = await request.get('/__fixture/state')
    expect(((await state.json()) as { calls: string[] }).calls).toHaveLength(1)
})
