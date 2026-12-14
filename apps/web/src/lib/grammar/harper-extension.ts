import { EditorState, Transaction } from '@codemirror/state'
import type { Extension } from '@codemirror/state'
import { EditorView, ViewPlugin, keymap } from '@codemirror/view'
import { isolateHistory } from '@codemirror/commands'
import {
    closeLintPanel,
    openLintPanel,
    linter,
    lintKeymap,
    previousDiagnostic,
    setDiagnostics,
    setDiagnosticsEffect,
} from '@codemirror/lint'
import type { Action, Diagnostic } from '@codemirror/lint'
import { proseRange, textLength } from '../editor/input-extensions'
import type { LengthUnit } from '../editor/input-extensions'
import { HarperClient } from './harper-client'
import { sameIdentity, validWord } from './types'
import type {
    Analyzer,
    Finding,
    GrammarSettings,
    GrammarStatus,
    Identity,
    RequestBody,
} from './types'

export type GrammarSuggestionAction = Action & {
    kind: 'suggestion'
    label: string
}

export type GrammarManagementAction = Action & {
    kind: 'ignore' | 'dictionary'
}

type Configuration = Omit<GrammarSettings, 'onEnabledChange'> & {
    parser: 'plaintext' | 'markdown'
    disabled: boolean
    maxLength: number
    maxLengthUnit?: LengthUnit
    syntaxGeneration?: number
}

const initial: Configuration = {
    enabled: false,
    parser: 'plaintext',
    disabled: false,
    maxLength: Infinity,
}

export class HarperController {
    private view?: EditorView
    private settings = initial
    private fingerprint = ''
    private session = 0
    private revision = 0
    private generation = 0
    private requestID = 0
    private analyzer?: Analyzer
    private timer?: ReturnType<typeof setTimeout>
    private busy = false
    private dirty = false
    private dead = false
    private words = new Set<string>()
    private ignored = ''
    private status: GrammarStatus = { phase: 'off', count: 0 }
    readonly extension: Extension
    private readonly notify: (status: GrammarStatus) => void
    private readonly createAnalyzer?: () => Analyzer
    private readonly onReview?: () => void
    constructor(
        notify: (status: GrammarStatus) => void,
        createAnalyzer?: () => Analyzer,
        onReview?: () => void,
    ) {
        this.onReview = onReview
        this.notify = notify
        this.createAnalyzer = createAnalyzer
        this.extension = [
            linter(null, { delay: 0 }),
            keymap.of([
                ...lintKeymap.map((binding) => ({
                    ...binding,
                    run: (view: EditorView) => {
                        if (!this.settings.enabled || this.settings.disabled)
                            return false

                        if (binding.run === openLintPanel && this.onReview) {
                            this.onReview()

                            return true
                        }

                        return binding.run?.(view) ?? false
                    },
                })),
                {
                    key: 'Shift-F8',
                    run: (view: EditorView) =>
                        this.settings.enabled &&
                        !this.settings.disabled &&
                        previousDiagnostic(view),
                },
            ]),
            EditorState.transactionExtender.of((transaction) =>
                transaction.docChanged
                    ? { effects: setDiagnosticsEffect.of([]) }
                    : null,
            ),
            ViewPlugin.define((view) => {
                this.view = view

                return {
                    update: (update) => {
                        if (update.docChanged) {
                            this.revision++
                            this.schedule()
                        }
                    },
                    destroy: () => this.destroy(),
                }
            }),
        ]
    }
    configure(settings: Configuration) {
        const fingerprint = JSON.stringify({
            ...settings,
            rules: Object.entries(settings.rules ?? {}).sort(),
        })

        this.settings = settings

        if (fingerprint === this.fingerprint) return
        this.fingerprint = fingerprint
        this.generation++
        this.stop()
        this.clear()

        if (!settings.enabled || settings.disabled) {
            this.report('off')

            if (!settings.enabled && this.view) closeLintPanel(this.view)

            return
        }

        this.start()
    }
    compositionEnded() {
        this.schedule()
    }
    private report(phase: GrammarStatus['phase'], count = 0, message?: string) {
        this.status = { phase, count, message }

        if (!this.dead) this.notify(this.status)
    }
    private clear() {
        if (this.view && !this.dead)
            this.view.dispatch(setDiagnostics(this.view.state, []))
    }
    private stop() {
        clearTimeout(this.timer)
        this.session++
        this.analyzer?.dispose()
        this.analyzer = undefined
        this.busy = false
        this.dirty = false
    }
    private identity(): Identity {
        return {
            session: this.session,
            revision: this.revision,
            generation: this.generation,
            request: ++this.requestID,
        }
    }
    private current(identity: Identity, text: string) {
        return (
            !this.dead &&
            this.settings.enabled &&
            !this.settings.disabled &&
            identity.session === this.session &&
            identity.revision === this.revision &&
            identity.generation === this.generation &&
            this.view?.state.doc.toString() === text &&
            !this.view.compositionStarted
        )
    }
    private fail(cause: unknown, session: number) {
        if (session !== this.session || this.dead) return
        this.stop()
        this.clear()
        this.report(
            'unavailable',
            0,
            cause instanceof Error
                ? cause.message
                : 'Local grammar checking failed.',
        )
    }
    private start() {
        const session = this.session
        this.report('loading')
        this.busy = true

        try {
            const analyzer =
                this.createAnalyzer?.() ??
                new HarperClient(undefined, (error) =>
                    this.fail(error, session),
                )

            this.analyzer = analyzer
            const identity = this.identity()
            void analyzer
                .request(identity, {
                    kind: 'setup',
                    dialect: this.settings.dialect,
                    rules: this.settings.rules,
                    words: [...this.words],
                    ignored: this.ignored,
                })
                .then((result) => {
                    if (session !== this.session || this.dead) return

                    if (
                        !sameIdentity(result.identity, identity) ||
                        result.body.kind !== 'ready'
                    )
                        throw new Error('Invalid grammar setup response.')
                    this.busy = false
                    this.schedule()
                })
                .catch((cause: unknown) => this.fail(cause, session))
        } catch (error) {
            this.fail(error, session)
        }
    }
    retry() {
        if (!this.settings.enabled || this.settings.disabled || this.dead)
            return
        this.generation++
        this.stop()
        this.clear()
        this.start()
    }
    private schedule() {
        clearTimeout(this.timer)

        if (
            !this.analyzer ||
            !this.view ||
            this.dead ||
            !this.settings.enabled ||
            this.settings.disabled
        )
            return
        this.dirty = true
        this.report(this.busy ? this.status.phase : 'checking')

        if (this.view.compositionStarted) return
        this.timer = setTimeout(() => {
            void this.analyze()
        }, this.settings.delayMs ?? 400)
    }
    private async analyze() {
        const view = this.view,
            analyzer = this.analyzer

        if (
            !view ||
            !analyzer ||
            this.busy ||
            !this.dirty ||
            view.compositionStarted ||
            this.dead
        )
            return
        this.busy = true
        this.dirty = false

        const identity = this.identity(),
            text = view.state.doc.toString()

        this.report('checking')

        try {
            const result = await analyzer.request(identity, {
                kind: 'lint',
                text,
                parser: this.settings.parser,
            })

            if (
                !sameIdentity(identity, result.identity) ||
                result.body.kind !== 'diagnostics'
            )
                throw new Error('Invalid grammar analysis response.')

            if (this.current(identity, text)) {
                const diagnostics = result.body.findings.flatMap((finding) =>
                    this.validFinding(finding, text)
                        ? [this.diagnostic(finding, identity, text)]
                        : [],
                )

                view.dispatch(setDiagnostics(view.state, diagnostics))
                this.report('ready', diagnostics.length)
            }
        } catch (error) {
            this.fail(error, identity.session)
        } finally {
            if (identity.session === this.session && !this.dead) {
                this.busy = false

                if (this.dirty) this.schedule()
            }
        }
    }
    private allowed(from: number, to: number) {
        return (
            this.settings.parser !== 'markdown' ||
            (!!this.view && proseRange(this.view.state, from, to))
        )
    }
    private validFinding(finding: Finding, text: string) {
        return (
            Number.isInteger(finding.from) &&
            Number.isInteger(finding.to) &&
            finding.from >= 0 &&
            finding.to >= finding.from &&
            finding.to <= text.length &&
            text.slice(finding.from, finding.to) === finding.original &&
            this.allowed(finding.from, finding.to) &&
            finding.edits.every(
                (edit) =>
                    Number.isInteger(edit.from) &&
                    Number.isInteger(edit.to) &&
                    edit.from >= finding.from &&
                    edit.to >= edit.from &&
                    edit.to <= finding.to,
            )
        )
    }
    private diagnostic(
        finding: Finding,
        identity: Identity,
        text: string,
    ): Diagnostic {
        const validate = (view: EditorView, from: number, to: number) => {
            if (
                view !== this.view ||
                !this.current(identity, text) ||
                view.state.readOnly ||
                from !== finding.from ||
                to !== finding.to ||
                view.state.sliceDoc(from, to) !== finding.original ||
                !this.allowed(from, to)
            ) {
                this.schedule()

                return false
            }

            return true
        }

        const actions: (GrammarSuggestionAction | GrammarManagementAction)[] =
            finding.edits.map((edit) => ({
                kind: 'suggestion',
                name: edit.insert
                    ? `${edit.from === edit.to ? 'Insert' : 'Replace with'} "${edit.insert}"`
                    : 'Remove',
                label:
                    edit.insert.trim() ||
                    (edit.insert ? 'Insert whitespace' : 'Remove'),
                apply: (view, from, to) => {
                    if (!validate(view, from, to)) return

                    if (
                        textLength(
                            text.slice(0, edit.from) +
                                edit.insert +
                                text.slice(edit.to),
                            this.settings.maxLengthUnit,
                        ) > this.settings.maxLength
                    ) {
                        this.report(
                            'ready',
                            this.status.count,
                            'This correction exceeds the character limit.',
                        )

                        return
                    }

                    if (!this.allowed(edit.from, edit.to)) {
                        this.schedule()

                        return
                    }

                    view.dispatch({
                        changes: edit,
                        annotations: [
                            isolateHistory.of('full'),
                            Transaction.userEvent.of('input.correct'),
                        ],
                    })
                },
            }))

        actions.push({
            name: 'Ignore',
            kind: 'ignore',
            apply: (view, from, to) => {
                if (validate(view, from, to))
                    void this.mutate({
                        kind: 'ignore',
                        text,
                        lintJSON: finding.lintJSON,
                    })
            },
        })

        if (
            this.settings.allowDictionaryAdd !== false &&
            finding.spelling &&
            validWord(finding.original)
        ) {
            actions.push({
                name: 'Add to dictionary',
                kind: 'dictionary',
                apply: (view, from, to) => {
                    if (validate(view, from, to))
                        void this.mutate({
                            kind: 'dictionary',
                            word: finding.original,
                        })
                },
            })
        }

        return {
            from: finding.from,
            to: finding.to,
            severity: 'warning',
            message: finding.message,
            source: 'Harper',
            actions,
        }
    }
    private async mutate(body: RequestBody) {
        const analyzer = this.analyzer

        if (!analyzer || this.busy) return
        clearTimeout(this.timer)
        this.generation++
        this.clear()
        this.busy = true
        this.dirty = true
        const identity = this.identity()
        this.report('checking')

        try {
            const result = await analyzer.request(identity, body)

            if (identity.session !== this.session || this.dead) return

            if (!sameIdentity(identity, result.identity))
                throw new Error('Invalid grammar action response.')

            if (body.kind === 'dictionary' && result.body.kind === 'dictionary')
                this.words.add(body.word)
            else if (body.kind === 'ignore' && result.body.kind === 'ignored')
                this.ignored = result.body.ignored
            else throw new Error('Invalid grammar action response.')
            this.busy = false
            this.schedule()
        } catch (error) {
            this.fail(error, identity.session)
        }
    }
    destroy() {
        this.dead = true
        this.stop()
        this.view = undefined
        this.words.clear()
        this.ignored = ''
    }
}
