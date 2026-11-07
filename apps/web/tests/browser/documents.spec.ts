import { test, expect, scan } from './fixtures'

test('direct upload page shows processing, indexed success, and actionable errors', async ({
    page,
    request,
    baseURL,
}, info) => {
    await request.post('/__fixture/reset', { data: { mode: 'pending' } })
    await page.route('**/api/documents/upload', async (route) => {
        await route.continue({ url: `${baseURL}/__fixture/documents/upload` })
    })
    await page.goto('/documents')
    await expect(
        page.getByRole('heading', { name: 'Upload documents' }),
    ).toBeVisible()
    await page.getByLabel('Select documents').setInputFiles([
        {
            name: 'guide.txt',
            mimeType: 'text/plain',
            buffer: Buffer.from('A readable guide.'),
        },
        {
            name: 'notes.md',
            mimeType: 'text/markdown',
            buffer: Buffer.from('Notes about games.'),
        },
    ])
    await scan(page, info, 'selected-documents')
    await page.getByRole('button', { name: 'Upload selected files' }).click()
    await expect(page.getByText(/Waiting for indexing/)).toBeVisible()
    await expect(page.getByText(/Indexed successfully/)).toHaveCount(0)
    await request.post('/__fixture/release')
    await expect(page.getByText(/Indexed successfully/)).toBeVisible()
    await expect(page.getByText(/ClamAV is unavailable/)).toBeVisible()
    await expect(
        page.getByRole('button', { name: 'Upload selected files' }),
    ).toHaveCSS('opacity', '1')
    await scan(page, info, 'upload-results')
    expect(
        await page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
    ).toBe(true)
    await info.attach('documents-page', {
        body: await page.screenshot({ fullPage: true }),
        contentType: 'image/png',
    })
    await page.goto('/')
    await expect(page.getByRole('link', { name: /documents/i })).toHaveCount(0)
})
