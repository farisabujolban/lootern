import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { EditorView } from '@codemirror/view'
import { expect, test, vi } from 'vitest'
import { ClarificationCard } from '../src/components/chat/clarification-card'
import { pending, request } from './clarification-fixtures'
import type { Answer } from '../src/clarification-contract'

const questionnaire = { ...pending, questions: [pending.questions[2]] }

function edit(text: string) {
    const view = EditorView.findFromDOM(screen.getByRole('textbox'))!
    act(() =>
        view.dispatch({
            changes: { from: 0, to: view.state.doc.length, insert: text },
        }),
    )
}

test('freeform editing restores drafts, caps Unicode characters, and submits only explicitly', async () => {
    const onSubmit = vi.fn(),
        onDraft = vi.fn<(answers: Answer[]) => void>(),
        user = userEvent.setup()

    const props = { pending: questionnaire, disabled: false, onSubmit, onDraft }

    const { unmount } = render(
        <ClarificationCard {...props} initialAnswers={[request.answers[2]]} />,
    )

    const field = screen.getByRole('textbox', { name: 'Any details?' })
    expect(field).toHaveTextContent('short')
    expect(field).toHaveAttribute('aria-required', 'true')
    expect(screen.getByRole('button', { name: /^Grammar/ })).toBeVisible()
    expect(screen.queryByRole('combobox')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Ask Lootern' })).toBeNull()
    edit('😀'.repeat(11))
    expect(onDraft).toHaveBeenLastCalledWith([
        { ...request.answers[2], text: '😀'.repeat(10) },
    ])
    expect(onSubmit).not.toHaveBeenCalled()
    const draft = onDraft.mock.lastCall![0]
    unmount()
    render(<ClarificationCard {...props} initialAnswers={draft} />)
    expect(screen.getByRole('textbox')).toHaveTextContent('😀'.repeat(10))
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))
    expect(onSubmit).toHaveBeenCalledExactlyOnceWith(draft)
})

test('validation associates errors and focuses a missing freeform answer from another question', async () => {
    const onSubmit = vi.fn(),
        user = userEvent.setup()

    render(
        <ClarificationCard
            pending={{
                ...pending,
                questions: [pending.questions[0], pending.questions[2]],
            }}
            disabled={false}
            onSubmit={onSubmit}
            onDraft={() => {}}
            initialAnswers={[request.answers[0]]}
        />,
    )
    fireEvent.click(screen.getByText('Submit answers'))
    const field = screen.getByRole('textbox', { name: 'Any details?' })
    await waitFor(() => expect(field).toHaveFocus())
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(field).toHaveAccessibleDescription(
        expect.stringContaining('Answer this required question.'),
    )
    edit('short')
    expect(field).toHaveAttribute('aria-invalid', 'false')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(onSubmit).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))
    expect(onSubmit).toHaveBeenCalledExactlyOnceWith([
        request.answers[0],
        request.answers[2],
    ])
})

test('over-limit restored answers remain visible and invalid until edited; disabled inputs and controls stay disabled', async () => {
    const onSubmit = vi.fn(),
        onDraft = vi.fn(),
        user = userEvent.setup()

    const props = {
        pending: questionnaire,
        onSubmit,
        onDraft,
        initialAnswers: [{ ...request.answers[2], text: 'a'.repeat(11) }],
    }

    const { rerender } = render(
        <ClarificationCard {...props} disabled={false} />,
    )

    const field = screen.getByRole('textbox')
    expect(field).toHaveTextContent('a'.repeat(11))
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))
    expect(screen.getByRole('alert')).toHaveTextContent('too long')
    expect(field).toHaveAttribute('aria-invalid', 'true')
    edit('short')
    rerender(<ClarificationCard {...props} disabled />)
    expect(field).toHaveAttribute('contenteditable', 'false')
    expect(field).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByRole('button', { name: /^Grammar/ })).toBeDisabled()
    expect(
        screen.getByRole('button', { name: 'Submit answers' }),
    ).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))
    expect(onSubmit).not.toHaveBeenCalled()
    expect(onDraft).toHaveBeenCalledExactlyOnceWith([request.answers[2]])
})
