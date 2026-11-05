import { Annotation, EditorState, Transaction } from '@codemirror/state'
import type { Extension } from '@codemirror/state'
import { EditorView, keymap } from '@codemirror/view'
import {
    historyKeymap,
    insertNewline,
    standardKeymap,
} from '@codemirror/commands'
import {
    ensureSyntaxTree,
    HighlightStyle,
    syntaxHighlighting,
} from '@codemirror/language'
import { tags } from '@lezer/highlight'
import type { LanguageDescription, LanguageSupport } from '@codemirror/language'

export type InputMode =
    | { kind: 'plain' }
    | { kind: 'code'; language: LanguageSupport | LanguageDescription }
    | { kind: 'markdown'; codeLanguages?: readonly LanguageDescription[] }

export const inputHighlighting = syntaxHighlighting(
    HighlightStyle.define([
        { tag: tags.keyword, color: 'var(--text-input-keyword, #c5b4ff)' },
        { tag: tags.string, color: 'var(--text-input-string, #b9dba5)' },
        { tag: tags.number, color: 'var(--text-input-number, #f2c879)' },
        { tag: tags.comment, color: 'var(--text-input-comment, #aaaaaa)' },
        { tag: tags.link, color: 'var(--text-input-link, #91caff)' },
        { tag: [tags.heading, tags.strong], fontWeight: 'bold' },
        { tag: tags.emphasis, fontStyle: 'italic' },
    ]),
)

export const externalValue = Annotation.define<boolean>()

export type LengthUnit = 'utf16' | 'codePoint'

export function textLength(text: string, unit: LengthUnit = 'utf16') {
    return unit === 'codePoint' ? [...text].length : text.length
}

export function safePrefix(
    text: string,
    length: number,
    unit: LengthUnit = 'utf16',
) {
    if (unit === 'codePoint')
        return [...text].slice(0, Math.max(0, length)).join('')
    let end = Math.max(0, length)

    if (end < text.length && end > 0 && /[\uD800-\uDBFF]/.test(text[end - 1]))
        end--

    return text.slice(0, end)
}

// Preserve the unchanged prefix/suffix so selections map through external edits.
export function replacement(before: string, after: string) {
    let from = 0,
        end = before.length,
        otherEnd = after.length

    while (from < end && from < otherEnd && before[from] === after[from]) from++

    if (from > 0 && /[\uD800-\uDBFF]/.test(before[from - 1])) from--

    while (
        end > from &&
        otherEnd > from &&
        before[end - 1] === after[otherEnd - 1]
    ) {
        end--
        otherEnd--
    }

    if (end < before.length && /[\uDC00-\uDFFF]/.test(before[end])) {
        end++
        otherEnd++
    }

    return { from, to: end, insert: after.slice(from, otherEnd) }
}

export function inputExtensions(
    maxLength: number,
    composing: () => boolean,
    unit: LengthUnit = 'utf16',
): Extension {
    return [
        EditorView.lineWrapping,
        keymap.of([
            { key: 'Enter', run: insertNewline },
            { key: 'Shift-Enter', run: insertNewline },
            ...historyKeymap,
            ...standardKeymap.filter(
                (binding) =>
                    binding.key !== 'Enter' && binding.key !== 'Mod-Enter',
            ),
        ]),
        EditorState.transactionFilter.of((transaction) => {
            if (
                !transaction.docChanged ||
                transaction.annotation(externalValue) ||
                composing() ||
                transaction.isUserEvent('input.type.compose')
            )
                return transaction

            let remaining = Math.max(
                0,
                maxLength -
                    textLength(transaction.startState.doc.toString(), unit),
            )

            const changes: { from: number; to: number; insert: string }[] = []
            transaction.changes.iterChanges(
                (from, to, _newFrom, _newTo, insert) => {
                    const available =
                        remaining +
                        textLength(
                            transaction.startState.sliceDoc(from, to),
                            unit,
                        )

                    const bounded = safePrefix(
                        insert.toString(),
                        available,
                        unit,
                    )

                    remaining = available - textLength(bounded, unit)
                    changes.push({ from, to, insert: bounded })
                },
            )

            if (
                textLength(transaction.newDoc.toString(), unit) <= maxLength ||
                textLength(transaction.newDoc.toString(), unit) <
                    textLength(transaction.startState.doc.toString(), unit)
            )
                return transaction
            // Keep other effects and map the intended selection back through the rejected tail.
            const bounded = transaction.startState.changes(changes)

            const mapping = transaction.changes.invertedDesc.composeDesc(
                bounded.desc,
            )

            return {
                changes: bounded,
                selection: transaction.newSelection.map(mapping),
                effects: transaction.effects,
                annotations: [
                    Transaction.userEvent.of(
                        transaction.annotation(Transaction.userEvent) ??
                            'input',
                    ),
                ],
            }
        }),
    ]
}

export function proseRange(state: EditorState, from: number, to: number) {
    const tree = ensureSyntaxTree(state, state.doc.length, 50)

    if (!tree) return false
    let safe = true
    tree.iterate({
        enter(node) {
            if (
                [
                    'FencedCode',
                    'CodeBlock',
                    'InlineCode',
                    'HTMLBlock',
                    'HTMLTag',
                ].includes(node.name)
            ) {
                if (from <= node.to && to >= node.from) safe = false

                return false
            }
        },
    })

    return safe
}
