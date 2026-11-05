import { act, fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { EditorView } from '@codemirror/view'
import { undo } from '@codemirror/commands'
import { javascript } from '@codemirror/lang-javascript'
import { TextInput } from '../src/components/ui/text-input'

function view() {
    return EditorView.findFromDOM(screen.getByRole('textbox'))!
}

test('React echoes and mode changes preserve selection/history; successful external clear resets undo', () => {
    const onChange = vi.fn()

    const { rerender } = render(
        <TextInput aria-label="Reusable" value="hello" onChange={onChange} />,
    )

    const editor = view()
    act(() =>
        editor.dispatch({
            changes: { from: 5, insert: ' world' },
            selection: { anchor: 2 },
        }),
    )
    expect(onChange).toHaveBeenLastCalledWith('hello world')
    rerender(
        <TextInput
            aria-label="Reusable"
            value="hello world"
            onChange={onChange}
            mode={{ kind: 'code', language: javascript() }}
        />,
    )
    expect(view()).toBe(editor)
    expect(editor.state.selection.main.head).toBe(2)
    act(() => {
        undo(editor)
    })
    expect(editor.state.doc.toString()).toBe('hello')
    rerender(<TextInput aria-label="Reusable" value="" onChange={onChange} />)
    expect(undo(editor)).toBe(false)
})

test('invalid external values remain visible and have ARIA invalid/required/disabled semantics', () => {
    render(
        <TextInput
            aria-label="Reusable"
            value="too long"
            onChange={() => {}}
            maxLength={3}
            disabled
            required
        />,
    )
    const field = screen.getByRole('textbox', { name: 'Reusable' })
    expect(field).toHaveAttribute('contenteditable', 'false')
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(field).toHaveAttribute('aria-required', 'true')
    expect(field).toHaveAttribute('aria-disabled', 'true')
    expect(field).toHaveTextContent('too long')
})

test('synthetic composition publishes only the committed bounded text and defers external replacement', async () => {
    const onChange = vi.fn()

    const { rerender } = render(
        <TextInput
            aria-label="Reusable"
            value="ab"
            onChange={onChange}
            maxLength={3}
        />,
    )

    const field = screen.getByRole('textbox'),
        editor = view()

    fireEvent.compositionStart(field)
    act(() => editor.dispatch({ changes: { from: 2, insert: '😀Z' } }))
    expect(onChange).not.toHaveBeenCalled()
    rerender(
        <TextInput
            aria-label="Reusable"
            value="external"
            onChange={onChange}
            maxLength={3}
        />,
    )
    expect(editor.state.doc.toString()).toBe('ab😀Z')
    fireEvent.compositionEnd(field)
    await act(() => new Promise((resolve) => setTimeout(resolve, 20)))
    expect(editor.state.doc.toString()).toBe('external')
    expect(onChange).not.toHaveBeenCalled()
})

test('Unicode limits normalize composition and bound selected replacements by characters', async () => {
    const onChange = vi.fn()
    render(
        <TextInput
            aria-label="Unicode"
            value="😀"
            onChange={onChange}
            maxLength={2}
            maxLengthUnit="codePoint"
        />,
    )

    const field = screen.getByRole('textbox'),
        editor = view()

    fireEvent.compositionStart(field)
    act(() => editor.dispatch({ changes: { from: 2, insert: '😀XZ' } }))
    expect(onChange).not.toHaveBeenCalled()
    fireEvent.compositionEnd(field)
    await act(() => new Promise((resolve) => setTimeout(resolve, 20)))
    expect(onChange).toHaveBeenLastCalledWith('😀😀')
    act(() => editor.dispatch({ changes: { from: 0, to: 2, insert: 'XY' } }))
    expect(editor.state.doc.toString()).toBe('X😀')
    expect(onChange).toHaveBeenLastCalledWith('X😀')
})
