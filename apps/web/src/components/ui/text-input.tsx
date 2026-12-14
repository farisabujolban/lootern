import {
    useEffect,
    useCallback,
    useId,
    useLayoutEffect,
    useRef,
    useState,
} from 'react'
import type { CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import { Compartment, EditorState, Transaction } from '@codemirror/state'
import { EditorView, placeholder as editorPlaceholder } from '@codemirror/view'
import { history } from '@codemirror/commands'
import { LanguageDescription, LanguageSupport } from '@codemirror/language'
import { forEachDiagnostic } from '@codemirror/lint'
import type { Action, Diagnostic } from '@codemirror/lint'
import {
    externalValue,
    inputExtensions,
    inputHighlighting,
    replacement,
    safePrefix,
    textLength,
} from '@/lib/editor/input-extensions'
import type { InputMode, LengthUnit } from '@/lib/editor/input-extensions'
import { HarperController } from '@/lib/grammar/harper-extension'
import type {
    GrammarManagementAction,
    GrammarSuggestionAction,
} from '@/lib/grammar/harper-extension'
import type { GrammarSettings, GrammarStatus } from '@/lib/grammar/types'

type TextInputProps = {
    value: string
    onChange: (value: string) => void
    placeholder?: string
    disabled?: boolean
    maxLength?: number
    maxLengthUnit?: LengthUnit
    required?: boolean
    id?: string
    'aria-describedby'?: string
    'aria-invalid'?: boolean
    className?: string
    style?: CSSProperties
    scrollFade?: boolean
    mode?: InputMode
    grammar?: GrammarSettings
    grammarReviewInline?: boolean
    cspNonce?: string
    onEditor?: (view: EditorView | null) => void
    /** Optional host footer slot. Without it, controls appear below the editor. */
    grammarControlsContainer?: HTMLElement | null
} & (
    | { 'aria-label': string; 'aria-labelledby'?: string }
    | { 'aria-label'?: string; 'aria-labelledby': string }
)

type Instance = {
    view: EditorView
    controller: HarperController
    attributes: Compartment
    editing: Compartment
    language: Compartment
    limits: Compartment
    undo: Compartment
    hint: Compartment
    composing: boolean
    compositionBase: string
    deferredValue?: string
    languageGeneration: number
}

const plain: InputMode = { kind: 'plain' }

export function TextInput(props: TextInputProps) {
    const host = useRef<HTMLDivElement>(null)
    const latest = useRef(props)
    const instance = useRef<Instance | null>(null)

    const [status, setStatus] = useState<GrammarStatus>({
        phase: 'off',
        count: 0,
    })

    const [reviewOpen, setReviewOpen] = useState(false)
    const [reviewSide, setReviewSide] = useState<'above' | 'below'>('above')

    const showReview = useCallback(() => {
        setReviewSide(
            (host.current?.getBoundingClientRect().top ?? 0) >=
                Math.min(innerHeight * 0.4, 280)
                ? 'above'
                : 'below',
        )
        setReviewOpen(true)
    }, [])

    const [reviewItems, setReviewItems] = useState<
        { diagnostic: Diagnostic; from: number; to: number }[]
    >([])

    const reviewPanel = useRef<HTMLElement>(null)
    const description = useId()
    const reviewId = useId()

    const ariaLabel = props['aria-label'],
        ariaLabelledby = props['aria-labelledby'],
        ariaDescribedby = props['aria-describedby'],
        ariaInvalid = props['aria-invalid']

    useLayoutEffect(() => {
        latest.current = props
    })
    useEffect(() => {
        if (!host.current) return

        const controller = new HarperController(
            (status) => {
                setStatus(status)

                const items: {
                    diagnostic: Diagnostic
                    from: number
                    to: number
                }[] = []

                if (instance.current)
                    forEachDiagnostic(
                        instance.current.view.state,
                        (diagnostic, from, to) =>
                            items.push({ diagnostic, from, to }),
                    )
                setReviewItems(items)

                if (status.phase === 'off') setReviewOpen(false)
            },
            undefined,
            showReview,
        )

        const attributes = new Compartment(),
            editing = new Compartment(),
            language = new Compartment()

        const limits = new Compartment(),
            undo = new Compartment(),
            hint = new Compartment()

        const view = new EditorView({
            parent: host.current,
            state: EditorState.create({
                doc: latest.current.value,
                extensions: [
                    attributes.of([]),
                    editing.of([]),
                    language.of([]),
                    hint.of([]),
                    limits.of([]),
                    undo.of(history()),
                    controller.extension,
                    EditorView.cspNonce.of(
                        latest.current.cspNonce ??
                            document.querySelector<HTMLMetaElement>(
                                'meta[name="csp-nonce"]',
                            )?.content ??
                            '',
                    ),
                    EditorView.updateListener.of((update) => {
                        if (
                            update.docChanged &&
                            !instance.current?.composing &&
                            !update.view.compositionStarted &&
                            !update.transactions.some((transaction) =>
                                transaction.annotation(externalValue),
                            )
                        ) {
                            latest.current.onChange(update.state.doc.toString())
                        }
                    }),
                    EditorView.domEventHandlers({
                        compositionstart: () => {
                            const current = instance.current

                            if (current) {
                                current.composing = true
                                current.compositionBase =
                                    current.view.state.doc.toString()
                            }

                            return false
                        },
                        compositionend: () => {
                            // Let CodeMirror commit the browser's composition before normalizing or accepting React replacements.
                            setTimeout(() => {
                                const current = instance.current

                                if (!current || current.view !== view) return
                                current.composing = false
                                const text = view.state.doc.toString()

                                const change = replacement(
                                    current.compositionBase,
                                    text,
                                )

                                const max = latest.current.maxLength ?? Infinity
                                const unit = latest.current.maxLengthUnit

                                const available = Math.max(
                                    0,
                                    max -
                                        (textLength(
                                            current.compositionBase,
                                            unit,
                                        ) -
                                            textLength(
                                                current.compositionBase.slice(
                                                    change.from,
                                                    change.to,
                                                ),
                                                unit,
                                            )),
                                )

                                const insert = safePrefix(
                                    change.insert,
                                    available,
                                    unit,
                                )

                                if (insert !== change.insert)
                                    view.dispatch({
                                        changes: {
                                            from: change.from + insert.length,
                                            to:
                                                change.from +
                                                change.insert.length,
                                            insert: '',
                                        },
                                        annotations: [
                                            externalValue.of(true),
                                            Transaction.userEvent.of(
                                                'input.type.compose',
                                            ),
                                        ],
                                    })

                                if (current.deferredValue !== undefined) {
                                    syncValue(current, current.deferredValue)
                                    current.deferredValue = undefined
                                } else
                                    latest.current.onChange(
                                        view.state.doc.toString(),
                                    )
                                controller.compositionEnded()
                            }, 0)

                            return false
                        },
                    }),
                ],
            }),
        })

        instance.current = {
            view,
            controller,
            attributes,
            editing,
            language,
            limits,
            undo,
            hint,
            composing: false,
            compositionBase: '',
            languageGeneration: 0,
        }

        return () => {
            instance.current = null
            view.destroy()
        }
    }, [showReview])
    useEffect(() => {
        const view = instance.current?.view
        const onEditor = props.onEditor

        if (!view || !onEditor) return
        onEditor(view)

        return () => onEditor(null)
    }, [props.onEditor])
    useEffect(() => {
        const current = instance.current

        if (!current) return

        if (current.composing || current.view.compositionStarted)
            current.deferredValue = props.value
        else syncValue(current, props.value)
    }, [props.value])
    useEffect(() => {
        const current = instance.current

        if (!current) return

        const attrs = {
            role: 'textbox',
            'aria-multiline': 'true',
            'aria-required': String(!!props.required),
            'aria-disabled': String(!!props.disabled),
            'aria-invalid': String(
                !!ariaInvalid ||
                    textLength(props.value, props.maxLengthUnit) >
                        (props.maxLength ?? Infinity),
            ),
            'data-slot': 'input-group-control',
            spellcheck: 'false',
            'aria-describedby': [
                ariaDescribedby,
                props.grammar ? description : '',
            ]
                .filter(Boolean)
                .join(' '),
        }

        if (props.id) Object.assign(attrs, { id: props.id })

        if (ariaLabel) Object.assign(attrs, { 'aria-label': ariaLabel })

        if (ariaLabelledby)
            Object.assign(attrs, { 'aria-labelledby': ariaLabelledby })
        current.view.dispatch({
            effects: [
                current.attributes.reconfigure(
                    EditorView.contentAttributes.of(attrs),
                ),
                current.editing.reconfigure([
                    EditorState.readOnly.of(!!props.disabled),
                    EditorView.editable.of(!props.disabled),
                    EditorView.editorAttributes.of({
                        'data-disabled': String(!!props.disabled),
                    }),
                ]),
                current.hint.reconfigure(
                    props.placeholder
                        ? editorPlaceholder(props.placeholder)
                        : [],
                ),
                current.limits.reconfigure(
                    inputExtensions(
                        props.maxLength ?? Infinity,
                        () =>
                            current.composing ||
                            current.view.compositionStarted,
                        props.maxLengthUnit,
                    ),
                ),
            ],
        })
    }, [
        props.id,
        props.disabled,
        props.required,
        props.placeholder,
        props.maxLength,
        props.maxLengthUnit,
        props.value,
        ariaInvalid,
        ariaLabel,
        ariaLabelledby,
        ariaDescribedby,
        props.grammar,
        description,
    ])
    useEffect(() => {
        const current = instance.current

        if (!current) return
        const mode = props.mode ?? plain
        const generation = ++current.languageGeneration
        current.view.dispatch({ effects: current.language.reconfigure([]) })

        const install = (support: LanguageSupport) => {
            if (
                instance.current !== current ||
                generation !== current.languageGeneration
            )
                return
            // Install the parser only. Language support must not add completion, indentation, or editing shortcuts.
            current.view.dispatch({
                effects: current.language.reconfigure([
                    support.language,
                    inputHighlighting,
                ]),
            })
            current.controller.compositionEnded()
        }

        if (mode.kind === 'code') {
            if (mode.language instanceof LanguageDescription)
                void mode.language
                    .load()
                    .then(install)
                    .catch(() => {
                        /* Editing survives a failed optional highlighter. */
                    })
            else install(mode.language)
        } else if (mode.kind === 'markdown') {
            const descriptions = mode.codeLanguages ?? []
            // Exact allowlist matching. Fence labels never become imports or URLs.
            void Promise.all([
                import('@codemirror/lang-markdown'),
                Promise.allSettled(
                    descriptions.map((language) => language.load()),
                ),
            ])
                .then(([{ markdown }, results]) => {
                    if (
                        instance.current !== current ||
                        generation !== current.languageGeneration
                    )
                        return
                    install(
                        markdown({
                            addKeymap: false,
                            completeHTMLTags: false,
                            pasteURLAsLink: false,
                            codeLanguages: (name) => {
                                const index = descriptions.findIndex(
                                    (language) =>
                                        language.name.toLowerCase() ===
                                            name.toLowerCase() ||
                                        language.alias.includes(
                                            name.toLowerCase(),
                                        ),
                                )

                                const result = results[index]

                                return result?.status === 'fulfilled'
                                    ? result.value.language
                                    : null
                            },
                        }),
                    )
                })
                .catch(() => {
                    /* Preserve editing if the optional Markdown chunk cannot load. */
                })
        }
    }, [props.mode])
    useEffect(() => {
        const mode = props.mode ?? plain
        instance.current?.controller.configure({
            ...props.grammar,
            enabled: !!props.grammar?.enabled && mode.kind !== 'code',
            parser: mode.kind === 'markdown' ? 'markdown' : 'plaintext',
            syntaxGeneration: instance.current?.languageGeneration,
            disabled: !!props.disabled,
            maxLength: props.maxLength ?? Infinity,
            maxLengthUnit: props.maxLengthUnit,
        })
    }, [
        props.grammar,
        props.mode,
        props.disabled,
        props.maxLength,
        props.maxLengthUnit,
    ])
    useEffect(() => {
        const panel = reviewPanel.current

        if (!reviewOpen || !panel) return
        panel.focus()

        const escape = (event: KeyboardEvent) => {
            if (event.key === 'Escape') {
                event.preventDefault()
                setReviewOpen(false)
                instance.current?.view.focus()
            }
        }

        panel.addEventListener('keydown', escape)

        return () => panel.removeEventListener('keydown', escape)
    }, [reviewOpen])

    function closeReview() {
        setReviewOpen(false)
        instance.current?.view.focus()
    }

    const controls =
        props.grammar && props.mode?.kind !== 'code' ? (
            <div data-grammar-controls="" data-grammar-state={status.phase}>
                <button
                    type="button"
                    disabled={props.disabled || !props.grammar.enabled}
                    aria-expanded={reviewOpen}
                    aria-controls={reviewOpen ? reviewId : undefined}
                    title={
                        status.message ??
                        'Review grammar issues. Ctrl/Cmd+Shift+M also opens review.'
                    }
                    onClick={() => {
                        if (reviewOpen) setReviewOpen(false)
                        else showReview()
                    }}
                >
                    <MaterialSymbol name="spellcheck" />
                    <span className="sr-only">
                        Grammar{' '}
                        {status.phase === 'unavailable'
                            ? 'unavailable'
                            : status.count}
                    </span>
                </button>
                {props.grammar.onEnabledChange && (
                    <label title="Check English grammar locally in this input">
                        <input
                            type="checkbox"
                            aria-label="Check grammar"
                            checked={props.grammar.enabled}
                            disabled={props.disabled}
                            onChange={(event) =>
                                props.grammar?.onEnabledChange?.(
                                    event.target.checked,
                                )
                            }
                        />
                    </label>
                )}
                {status.phase === 'unavailable' && (
                    <button
                        type="button"
                        className="h-9 px-1.5 max-[500px]:h-7"
                        disabled={props.disabled}
                        onClick={() => instance.current?.controller.retry()}
                    >
                        Retry
                    </button>
                )}
            </div>
        ) : null

    return (
        <div
            className={['text-input', props.className]
                .filter(Boolean)
                .join(' ')}
            style={props.style}
            data-scroll-fade={props.scrollFade || undefined}
        >
            <div ref={host} />
            {reviewOpen && (
                <section
                    id={reviewId}
                    data-grammar-review=""
                    data-inline={props.grammarReviewInline || undefined}
                    data-side={reviewSide}
                    ref={reviewPanel}
                    tabIndex={-1}
                    aria-label="Grammar review"
                >
                    <header>
                        <span>Grammar review</span>
                        <button
                            data-grammar-close=""
                            type="button"
                            aria-label="Close grammar review"
                            title="Close grammar review"
                            onClick={closeReview}
                        >
                            <MaterialSymbol name="close" className="size-4" />
                        </button>
                    </header>
                    <div data-grammar-review-content="">
                        {status.message && (
                            <p role="status">{status.message}</p>
                        )}
                        {reviewItems.length ? (
                            <ul>
                                {reviewItems.map(
                                    ({ diagnostic, from, to }, index) => (
                                        <GrammarReviewItem
                                            key={`${from}-${to}-${index}`}
                                            diagnostic={diagnostic}
                                            disabled={props.disabled}
                                            onAction={(action) => {
                                                const view =
                                                    instance.current?.view

                                                if (view)
                                                    action.apply(view, from, to)
                                                reviewPanel.current?.focus()
                                            }}
                                        />
                                    ),
                                )}
                            </ul>
                        ) : (
                            <p>
                                {status.phase === 'checking' ||
                                status.phase === 'loading'
                                    ? 'Checking…'
                                    : status.phase === 'unavailable'
                                      ? 'Grammar checking is unavailable.'
                                      : 'No grammar issues.'}
                            </p>
                        )}
                    </div>
                </section>
            )}
            {props.grammarControlsContainer
                ? createPortal(controls, props.grammarControlsContainer)
                : controls}
            {props.grammar && (
                <span className="sr-only" id={description}>
                    English grammar suggestions are available in review. Tab
                    through actions, use Enter or Space to apply, and Escape to
                    close. Tab leaves the input.
                </span>
            )}
            <span role="status" aria-live="polite" className="sr-only">
                {status.phase === 'unavailable'
                    ? status.message
                    : status.phase === 'ready'
                      ? (status.message ?? `${status.count} grammar issues.`)
                      : ''}
            </span>
        </div>
    )
}

function isManagementAction(action: Action): action is GrammarManagementAction {
    return (
        'kind' in action &&
        (action.kind === 'ignore' || action.kind === 'dictionary')
    )
}

function isSuggestionAction(action: Action): action is GrammarSuggestionAction {
    return 'kind' in action && action.kind === 'suggestion'
}

function GrammarReviewItem({
    diagnostic,
    disabled,
    onAction,
}: {
    diagnostic: Diagnostic
    disabled?: boolean
    onAction: (action: Action) => void
}) {
    const actions = diagnostic.actions ?? []
    const suggestions = actions.filter((action) => !isManagementAction(action))
    const management = actions.filter(isManagementAction)

    return (
        <li>
            <p data-grammar-message="">{diagnostic.message}</p>
            {suggestions.length > 0 && (
                <div data-grammar-actions="suggestions">
                    {suggestions.map((action, index) => (
                        <button
                            key={index}
                            type="button"
                            disabled={disabled}
                            onClick={() => onAction(action)}
                        >
                            {isSuggestionAction(action)
                                ? action.label
                                : action.name}
                        </button>
                    ))}
                </div>
            )}
            {management.length > 0 && (
                <div data-grammar-actions="management">
                    {management.map((action) => (
                        <button
                            key={action.kind}
                            type="button"
                            disabled={disabled}
                            onClick={() => onAction(action)}
                        >
                            <MaterialSymbol
                                name={
                                    action.kind === 'ignore'
                                        ? 'delete'
                                        : 'library_add'
                                }
                                className="size-4"
                            />
                            {action.name}
                        </button>
                    ))}
                </div>
            )}
        </li>
    )
}

function syncValue(current: Instance, value: string) {
    const view = current.view

    if (view.state.doc.toString() === value) return

    if (value === '') view.dispatch({ effects: current.undo.reconfigure([]) })
    view.dispatch({
        changes: replacement(view.state.doc.toString(), value),
        annotations: [
            externalValue.of(true),
            Transaction.addToHistory.of(false),
        ],
    })

    if (value === '')
        view.dispatch({ effects: current.undo.reconfigure(history()) })
}
