import { LocalLinter, SuggestionKind } from 'harper.js'
import type { Lint } from 'harper.js'
import { binary } from 'harper.js/binary'
import type {
    Finding,
    WorkerRequest,
    WorkerResponse,
    ResultBody,
} from './types'
import { validWord } from './types'

// This entry point runs only in a dedicated worker. The DOM message methods
// included by this TypeScript project also type its worker message operations.
const scope = globalThis
let linter: LocalLinter | undefined
let lastLints: Lint[] = []
let lastText = ''

function releaseLints() {
    lastLints.forEach((lint) => lint.free())
    lastLints = []
}

async function handle({ body }: WorkerRequest): Promise<ResultBody> {
    if (body.kind === 'setup') {
        releaseLints()
        await linter?.dispose()
        linter = new LocalLinter({ binary, dialect: body.dialect })
        await linter.setup()

        if (body.rules) await linter.setLintConfig(body.rules)
        await linter.importWords(body.words)

        if (body.ignored) await linter.importIgnoredLints(body.ignored)

        return { kind: 'ready' }
    }

    if (!linter) throw new Error('Grammar has not been initialized.')

    if (body.kind === 'dictionary') {
        if (!validWord(body.word))
            throw new Error('Select a single word to add.')
        await linter.importWords([body.word])

        return { kind: 'dictionary' }
    }

    if (body.kind === 'ignore') {
        const lint = lastLints.find((lint) => lint.to_json() === body.lintJSON)

        if (!lint || lastText !== body.text)
            throw new Error('This finding is stale.')
        await linter.ignoreLint(body.text, lint)

        return { kind: 'ignored', ignored: await linter.exportIgnoredLints() }
    }

    releaseLints()
    const lints = await linter.lint(body.text, { language: body.parser })
    lastLints = lints
    lastText = body.text
    const findings: Finding[] = []

    try {
        for (const lint of lints) {
            const span = lint.span()

            const from = span.start,
                to = span.end

            span.free()
            // harper.js 3.0.0 exposes UTF-16 offsets. Assert the published binding's contract.
            const original = lint.get_problem_text()

            if (body.text.slice(from, to) !== original)
                throw new Error('Grammar offsets do not match the document.')
            const suggestions = lint.suggestions()

            try {
                findings.push({
                    from,
                    to,
                    original,
                    message: lint.message(),
                    spelling: lint.lint_kind() === 'Spelling',
                    lintJSON: lint.to_json(),
                    edits: suggestions.map((suggestion) => ({
                        from:
                            suggestion.kind() === SuggestionKind.InsertAfter
                                ? to
                                : from,
                        to,
                        insert:
                            suggestion.kind() === SuggestionKind.Remove
                                ? ''
                                : suggestion.get_replacement_text(),
                    })),
                })
            } finally {
                suggestions.forEach((suggestion) => suggestion.free())
            }
        }
    } catch (error) {
        releaseLints()
        throw error
    }

    return { kind: 'diagnostics', findings }
}

// Serialize initialization and mutations even if the host sends an unexpected overlap.
let queue = Promise.resolve()

scope.onmessage = (event: MessageEvent<WorkerRequest>) => {
    queue = queue.then(async () => {
        const request = event.data
        let body: ResultBody

        try {
            body = await handle(request)
        } catch (error) {
            // Keep the original exception and stack local. Never log the draft/request.
            console.error(`[grammar worker] ${request.body.kind} failed`, error)
            body = {
                kind: 'error',
                message:
                    'Local grammar checking failed. See the browser console for details. Retry to start a fresh worker.',
            }
        }

        scope.postMessage({
            identity: request.identity,
            body,
        } satisfies WorkerResponse)
    })
}
