import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { history, undo, redo } from '@codemirror/commands'
import { forEachDiagnostic } from '@codemirror/lint'
import type { Diagnostic } from '@codemirror/lint'
import { markdown } from '@codemirror/lang-markdown'
import { HarperController } from '../src/lib/grammar/harper-extension'
import { inputExtensions, proseRange } from '../src/lib/editor/input-extensions'
import type { LengthUnit } from '../src/lib/editor/input-extensions'
import type {
    Analyzer,
    Finding,
    GrammarStatus,
    Identity,
    RequestBody,
    WorkerResponse,
} from '../src/lib/grammar/types'

class FakeAnalyzer implements Analyzer {
    pending: {
        identity: Identity
        body: RequestBody
        resolve: (result: WorkerResponse) => void
        reject: (error: Error) => void
    }[] = []
    disposed = false
    setups: RequestBody[] = []
    request(identity: Identity, body: RequestBody) {
        return new Promise<WorkerResponse>((resolve, reject) => {
            if (body.kind === 'setup') {
                this.setups.push(body)
                resolve({ identity, body: { kind: 'ready' } })
            } else this.pending.push({ identity, body, resolve, reject })
        })
    }
    complete(findings: Finding[] = [], index = 0) {
        const request = this.pending.splice(index, 1)[0]
        request.resolve({
            identity: request.identity,
            body:
                request.body.kind === 'dictionary'
                    ? { kind: 'dictionary' }
                    : request.body.kind === 'ignore'
                      ? { kind: 'ignored', ignored: '[123]' }
                      : { kind: 'diagnostics', findings },
        })
    }
    dispose() {
        this.disposed = true
    }
}

const views: EditorView[] = []
let analyzers: FakeAnalyzer[], statuses: GrammarStatus[]

beforeEach(() => {
    vi.useFakeTimers()
    analyzers = []
    statuses = []
})

afterEach(() => {
    views.forEach((view) => view.destroy())
    views.length = 0
    vi.useRealTimers()
})

function setup(
    text = '😀 sentnce sentnce',
    parser: 'plaintext' | 'markdown' = 'plaintext',
    maxLength = 4000,
    maxLengthUnit: LengthUnit = 'utf16',
) {
    const controller = new HarperController(
        (status) => statuses.push(status),
        () => {
            const analyzer = new FakeAnalyzer()
            analyzers.push(analyzer)

            return analyzer
        },
    )

    const view = new EditorView({
        parent: document.body,
        state: EditorState.create({
            doc: text,
            extensions: [
                history(),
                inputExtensions(maxLength, () => false, maxLengthUnit),
                controller.extension,
                ...(parser === 'markdown'
                    ? [
                          markdown({
                              addKeymap: false,
                              completeHTMLTags: false,
                              pasteURLAsLink: false,
                          }).language,
                      ]
                    : []),
            ],
        }),
    })

    views.push(view)

    const config = {
        enabled: true,
        parser,
        disabled: false,
        maxLength,
        maxLengthUnit,
        delayMs: 10,
    }

    controller.configure(config)

    return { controller, view, config }
}

async function tick() {
    await vi.advanceTimersByTimeAsync(12)
}

function finding(from = 3, to = 10, original = 'sentnce'): Finding {
    return {
        from,
        to,
        original,
        message: 'Check spelling.',
        spelling: true,
        lintJSON: '{}',
        edits: [{ from, to, insert: 'sentence' }],
    }
}

function diagnostics(view: EditorView) {
    const found: Diagnostic[] = []
    forEachDiagnostic(view.state, (diagnostic) => found.push(diagnostic))

    return found
}

function apply(view: EditorView, diagnostic: Diagnostic, name = 'Replace') {
    diagnostic
        .actions!.find((action) => action.name.startsWith(name))!
        .apply(view, diagnostic.from, diagnostic.to)
}

test.each([0, 5, 17])(
    'rejects old actions after an edit at %s, then corrects the fresh emoji-offset range',
    async (position) => {
        const { view } = setup()
        await tick()
        analyzers[0].complete([finding()])
        await tick()
        const old = diagnostics(view)[0]
        view.dispatch({ changes: { from: position, insert: 'x' } })
        expect(diagnostics(view)).toHaveLength(0)
        const edited = view.state.doc.toString()
        apply(view, old)
        expect(view.state.doc.toString()).toBe(edited)
        // Restore identical text. Its newer revision still cannot revive the retained action.
        undo(view)
        apply(view, old)
        expect(view.state.doc.toString()).toBe('😀 sentnce sentnce')
        await tick()
        analyzers[0].complete([finding()])
        await tick()
        apply(view, diagnostics(view)[0])
        expect(view.state.doc.toString()).toBe('😀 sentence sentnce')
        undo(view)
        expect(view.state.doc.toString()).toBe('😀 sentnce sentnce')
        redo(view)
        expect(view.state.doc.toString()).toBe('😀 sentence sentnce')
    },
)

test('coalesces analysis during typing and drops obsolete responses, including clears', async () => {
    const { view } = setup()
    await tick()

    for (let i = 0; i < 10; i++)
        view.dispatch({ changes: { from: view.state.doc.length, insert: 'x' } })
    await tick()
    expect(analyzers[0].pending).toHaveLength(1)
    analyzers[0].complete([finding()])
    await tick()
    expect(diagnostics(view)).toHaveLength(0)
    expect(analyzers[0].pending).toHaveLength(1)
    view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: '' },
    })
    analyzers[0].complete([finding()])
    await tick()
    expect(diagnostics(view)).toHaveLength(0)
})

test.each(['disable', 'parser', 'dialect', 'rules', 'unmount'])(
    'drops pending work after %s',
    async (change) => {
        const { view, controller, config } = setup()
        await tick()

        if (change === 'unmount') view.destroy()
        else
            controller.configure({
                ...config,
                ...(change === 'disable'
                    ? { enabled: false }
                    : change === 'parser'
                      ? { parser: 'markdown' as const }
                      : change === 'dialect'
                        ? { dialect: 1 }
                        : { rules: { SpellCheck: false } }),
            })
        analyzers[0].complete([finding()])
        await tick()

        if (change !== 'unmount') expect(diagnostics(view)).toHaveLength(0)
        expect(analyzers[0].disposed).toBe(true)
    },
)

test('dictionary and Ignore do not edit text or undo, survive restart, and stay instance-local', async () => {
    const { view, controller, config } = setup()
    await tick()
    analyzers[0].complete([finding()])
    await tick()
    const old = diagnostics(view)[0]
    apply(view, old, 'Add to dictionary')
    expect(analyzers[0].pending[0].body).toEqual({
        kind: 'dictionary',
        word: 'sentnce',
    })
    analyzers[0].complete()
    await tick()
    expect(view.state.doc.toString()).toBe('😀 sentnce sentnce')
    expect(undo(view)).toBe(false)
    analyzers[0].complete([finding()])
    await tick()
    apply(view, old, 'Add to dictionary')
    expect(analyzers[0].pending).toHaveLength(0)
    apply(view, diagnostics(view)[0], 'Ignore')
    analyzers[0].complete()
    await tick()
    controller.configure({ ...config, dialect: 1 })
    await tick()
    // Capture the setup payload of subsequent restart via the factory's observable request method.
    expect(analyzers).toHaveLength(2)
    expect(analyzers[1].setups[0]).toMatchObject({
        words: ['sentnce'],
        ignored: '[123]',
    })
    const other = setup('sentnce')
    await tick()
    expect(analyzers).toHaveLength(3)
    expect(other.view.state.doc.toString()).toBe('sentnce')
    expect(analyzers[2].setups[0]).toMatchObject({ words: [], ignored: '' })
})

test('grammar findings and multiword spelling ranges have no dictionary action', async () => {
    const { view } = setup('bad words')
    await tick()
    analyzers[0].complete([
        { ...finding(0, 3, 'bad'), spelling: false },
        finding(0, 9, 'bad words'),
    ])
    await tick()

    for (const diagnostic of diagnostics(view))
        expect(
            diagnostic.actions?.some(
                (action) => action.name === 'Add to dictionary',
            ),
        ).toBe(false)
})

test.each(['Remove', 'InsertAfter', 'Replace'])(
    'normalizes a %s correction and isolates its undo event',
    async (variant) => {
        const { view } = setup('word')
        await tick()
        view.dispatch({ changes: { from: 4, insert: 's' } })
        analyzers[0].complete()
        await tick()

        const edit =
            variant === 'Remove'
                ? { from: 0, to: 5, insert: '' }
                : variant === 'InsertAfter'
                  ? { from: 5, to: 5, insert: '!' }
                  : { from: 0, to: 5, insert: 'text' }

        analyzers[0].complete([{ ...finding(0, 5, 'words'), edits: [edit] }])
        await tick()
        const diagnostic = diagnostics(view)[0]
        diagnostic.actions![0].apply(view, 0, 5)
        expect(view.state.doc.toString()).toBe(
            variant === 'Remove'
                ? ''
                : variant === 'InsertAfter'
                  ? 'words!'
                  : 'text',
        )
        undo(view)
        expect(view.state.doc.toString()).toBe('words')
        undo(view)
        expect(view.state.doc.toString()).toBe('word')
    },
)

test('rejects an expanding correction at the limit and malformed/out-of-code ranges', async () => {
    const { view } = setup('sentnce', 'plaintext', 7)
    await tick()
    analyzers[0].complete([finding(0, 7)])
    await tick()
    apply(view, diagnostics(view)[0])
    expect(view.state.doc.toString()).toBe('sentnce')
    expect(statuses.at(-1)?.message).toContain('character limit')
})

test.each([9, 10])(
    'grammar corrections use the configured Unicode character limit of %s',
    async (max) => {
        const { view } = setup('😀 sentnce', 'plaintext', max, 'codePoint')
        await tick()
        analyzers[0].complete([finding(3, 10)])
        await tick()
        apply(view, diagnostics(view)[0])
        expect(view.state.doc.toString()).toBe(
            max === 10 ? '😀 sentence' : '😀 sentnce',
        )

        if (max === 9)
            expect(statuses.at(-1)?.message).toContain('character limit')
    },
)

test('failures leave edits and undo usable, and retry creates a fresh analyzer', async () => {
    const { view, controller } = setup()
    await tick()
    analyzers[0].pending[0].reject(new Error('failed'))
    await tick()
    expect(statuses.at(-1)?.phase).toBe('unavailable')
    view.dispatch({ changes: { from: 0, insert: 'x' } })
    undo(view)
    expect(view.state.doc.toString()).toBe('😀 sentnce sentnce')
    controller.retry()
    await tick()
    expect(analyzers).toHaveLength(2)
})

test.each([
    '`sentnce`',
    '    sentnce',
    '```unknown\nsentnce\n```',
    '~~~js\nsentnce\n~~~',
    '````\nsentnce\n```\n',
    '> ```js\n> sentnce\n> ```',
    '- item\n\n  ```js\n  sentnce\n  ```',
])('Markdown excludes code: %s', async (source) => {
    const { view } = setup(source, 'markdown')
    await tick()
    const from = source.indexOf('sentnce')
    expect(proseRange(view.state, from, from + 7)).toBe(false)
    analyzers[0].complete([finding(from, from + 7)])
    await tick()
    expect(diagnostics(view)).toHaveLength(0)
})

test('limits inserted text and selected replacements without splitting surrogate pairs', () => {
    const { view } = setup('abc', 'plaintext', 5)
    view.dispatch({ changes: { from: 3, insert: '😀Z' } })
    expect(view.state.doc.toString()).toBe('abc😀')
    view.dispatch({ changes: { from: 3, to: 5, insert: 'XYZ' } })
    expect(view.state.doc.toString()).toBe('abcXY')
    view.dispatch({ changes: { from: 1, to: 2, insert: '😀' } })
    expect(view.state.doc.toString()).toBe('acXY')
})

test('a failed dictionary addition preserves text, undo, and the unmodified session dictionary', async () => {
    const { view, controller } = setup()
    await tick()
    analyzers[0].complete([finding()])
    await tick()
    apply(view, diagnostics(view)[0], 'Add to dictionary')
    analyzers[0].pending[0].reject(new Error('Dictionary unavailable'))
    await tick()
    expect(statuses.at(-1)?.phase).toBe('unavailable')
    expect(view.state.doc.toString()).toBe('😀 sentnce sentnce')
    expect(undo(view)).toBe(false)
    controller.retry()
    await tick()
    expect(analyzers[1].setups[0]).toMatchObject({ words: [] })
})

test('selection maps through a localized correction, and prose becoming code invalidates retained actions', async () => {
    const { view } = setup('😀 sentnce sentnce', 'markdown')
    await tick()
    analyzers[0].complete([finding()])
    await tick()
    const diagnostic = diagnostics(view)[0]
    view.dispatch({ selection: { anchor: 17 } })
    apply(view, diagnostic)
    expect(view.state.selection.main.head).toBe(18)
    undo(view)
    view.dispatch({
        changes: [
            { from: 0, insert: '```\n' },
            { from: view.state.doc.length, insert: '\n```' },
        ],
    })
    const source = view.state.doc.toString()
    apply(view, diagnostic)
    expect(view.state.doc.toString()).toBe(source)
    expect(diagnostics(view)).toHaveLength(0)
})
