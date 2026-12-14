import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { CopyMessage } from '../src/components/chat/copy-message'

test('copies the selected message literally without changing another message', async () => {
    const user = userEvent.setup()
    const write = vi.spyOn(navigator.clipboard, 'writeText')
    render(
        <>
            <CopyMessage text="First question" label="Copy question" />
            <CopyMessage
                text={'**game** <script>literal</script>\nSecond line'}
                label="Copy answer"
            />
        </>,
    )
    const question = screen.getByRole('button', { name: 'Copy question' })
    const answer = screen.getByRole('button', { name: 'Copy answer' })
    await user.click(answer)
    expect(write).toHaveBeenCalledExactlyOnceWith(
        '**game** <script>literal</script>\nSecond line',
    )
    expect(answer).toHaveAccessibleName('Copy answer: Copied')
    expect(answer.querySelector('svg')).toHaveAttribute('data-symbol', 'check')
    expect(answer).toHaveTextContent(/^$/)
    expect(question.querySelector('svg')).toHaveAttribute(
        'data-symbol',
        'content_copy',
    )
    expect(screen.getByText('Copied to clipboard.')).toBeVisible()
    await user.click(question)
    expect(write).toHaveBeenLastCalledWith('First question')
})

test('reports clipboard failure and lets the user retry', async () => {
    const user = userEvent.setup()

    const write = vi
        .spyOn(navigator.clipboard, 'writeText')
        .mockRejectedValueOnce(new Error('Clipboard denied'))
        .mockResolvedValueOnce(undefined)

    render(<CopyMessage text="Answer text" label="Copy answer" />)
    const copy = screen.getByRole('button', { name: 'Copy answer' })
    await user.click(copy)
    expect(screen.getByRole('status')).toHaveTextContent(
        'Could not copy. Try again.',
    )
    expect(copy.querySelector('svg')).toHaveAttribute(
        'data-symbol',
        'content_copy',
    )
    expect(copy).toBeEnabled()
    await user.click(copy)
    expect(write).toHaveBeenCalledTimes(2)
    expect(screen.getByRole('status')).toHaveTextContent('Copied to clipboard.')
})
