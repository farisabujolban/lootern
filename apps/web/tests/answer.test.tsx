import { render, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { Answer } from '../src/components/chat/answer'

function renderAnswer(answer: string) {
    return render(
        <Answer result={{ request_id: 'markdown', answer, limitations: [] }} />,
    )
}

test('renders schema lists, inline code, headings, SQL blocks, and tables', () => {
    renderAnswer(
        '## Database\n\n- **`game`**: `appid`, `title`\n- **`category`**: `name`\n\n```sql\nSELECT title FROM game;\n```\n\n| Table | Column |\n| --- | --- |\n| game | appid |',
    )
    const article = screen.getByRole('article', { name: 'Answer' })
    expect(
        within(article).getByRole('heading', { name: 'Database' }),
    ).toBeVisible()
    expect(within(article).getAllByRole('listitem')).toHaveLength(2)
    expect(article.querySelector('strong > code')).toHaveTextContent('game')
    expect(article.querySelector('pre > code')).toHaveTextContent(
        'SELECT title FROM game;',
    )
    expect(within(article).getByRole('table')).toBeVisible()
    expect(article).not.toHaveTextContent('**')
})

test('keeps raw HTML inert, filters unsafe links, and never loads generated images', () => {
    renderAnswer(
        '<script>alert(1)</script>\n\n<img src="https://example.com/track" onerror="alert(1)">\n\n[unsafe](javascript:alert%281%29)\n\n[safe](https://example.com/docs)\n\n![tracking](https://example.com/pixel.png)',
    )
    const article = screen.getByRole('article', { name: 'Answer' })
    expect(article.querySelector('script, img')).toBeNull()
    expect(article).toHaveTextContent('<script>alert(1)</script>')
    expect(within(article).getByText('unsafe')).not.toHaveAttribute(
        'href',
        expect.stringMatching(/javascript:/i),
    )
    expect(within(article).getByRole('link', { name: 'safe' })).toHaveAttribute(
        'href',
        'https://example.com/docs',
    )
})
