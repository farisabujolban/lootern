import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { z } from 'zod'
import { sendMessage, type TableAttachment } from '../src/api'
import { Answer } from '../src/components/chat/answer'

const table: TableAttachment = {
    id: 'fixed-result',
    title: 'Query rows',
    columns: [
        { key: 'value', label: 'Value', format: 'number' },
        { key: 'name', label: 'Value', format: 'text' },
        { key: 'known', label: 'Known', format: 'boolean' },
    ],
    rows: Array.from({ length: 12 }, (_, i) => ({
        value: [100, 2, 10, 4, 5, 6, 7, 8, 9, 1, 3, 11][i],
        name: i === 0 ? '<script>alert(1)</script>' : `Row ${i}`,
        known: i === 0 ? null : i % 2 === 0,
    })),
    metadata: { query_truncated: true },
}

function mockResponse(tables: z.infer<ReturnType<typeof z.json>>) {
    const mock = vi.fn<typeof fetch>().mockResolvedValue(
        Response.json({
            request_id: 'fixed',
            answer: 'Explanation of these rows.',
            limitations: [],
            tables,
        }),
    )

    vi.stubGlobal('fetch', mock)

    return mock
}

afterEach(() => vi.unstubAllGlobals())

test('transport and answer render text and multiple tables; numeric sorting and pagination stay local', async () => {
    const fetch = mockResponse([
        table,
        { ...table, id: 'empty', title: 'Empty rows', rows: [] },
    ])

    render(<Answer result={await sendMessage('Show results')} />)
    expect(screen.getByText('Explanation of these rows.')).toBeVisible()
    expect(screen.getAllByRole('table')).toHaveLength(2)
    expect(screen.getByText('No results.')).toBeVisible()

    const region = screen.getByRole('region', {
        name: 'Query rows',
    })

    expect(within(region).getByText('Unknown')).toBeVisible()
    expect(within(region).getAllByText('Yes')[0]).toBeVisible()
    expect(within(region).getAllByText('No')[0]).toBeVisible()
    expect(within(region).getByText('<script>alert(1)</script>')).toBeVisible()
    expect(region.querySelector('script')).toBeNull()
    const user = userEvent.setup()
    await user.click(
        within(region).getByRole('button', { name: 'Sort Value, column 1' }),
    )
    expect(region.querySelector('tbody tr td')?.textContent).toBe('1')
    await user.click(within(region).getByRole('button', { name: 'Next' }))
    expect(within(region).getByText('Page 2 of 2')).toBeVisible()
    expect(within(region).getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(within(region).getByText('100')).toBeVisible()
    expect(fetch).toHaveBeenCalledTimes(1)
})

test.each([
    [null],
    [{ ...table, columns: [{ key: 'x', label: 'X', format: 'html' }] }],
    [{ ...table, rows: [{ value: { html: '<b>X</b>' } }] }],
    [{ ...table, rows: [{ value: 1, name: 'x', known: 'yes' }] }],
    [table, table],
    [{ ...table, rows: Array.from({ length: 51 }, () => table.rows[0]) }],
    [{ ...table, rows: [{ value: 1, name: 'x'.repeat(65536), known: true }] }],
    [
        {
            ...table,
            columns: [
                {
                    key: 'value',
                    label: 'Value',
                    format: 'number',
                    cell: 'alert(1)',
                },
            ],
        },
    ],
])('rejects malformed or oversized attachments %#', async (...tables) => {
    mockResponse(tables)
    await expect(sendMessage('Show results')).rejects.toThrow(
        'unexpected table attachment',
    )
})
