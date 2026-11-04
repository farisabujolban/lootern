import type {
    Analyzer,
    Finding,
    Identity,
    RequestBody,
    WorkerResponse,
    WorkerRequest,
} from './types'
import { sameIdentity } from './types'

function record(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null
}
function finding(value: unknown): value is Finding {
    return (
        record(value) &&
        Number.isInteger(value.from) &&
        Number.isInteger(value.to) &&
        typeof value.message === 'string' &&
        typeof value.original === 'string' &&
        typeof value.spelling === 'boolean' &&
        typeof value.lintJSON === 'string' &&
        Array.isArray(value.edits) &&
        value.edits.every(
            (edit: unknown) =>
                record(edit) &&
                Number.isInteger(edit.from) &&
                Number.isInteger(edit.to) &&
                typeof edit.insert === 'string',
        )
    )
}
function response(value: unknown): value is WorkerResponse {
    if (!record(value) || !record(value.identity) || !record(value.body))
        return false
    if (
        !['session', 'revision', 'generation', 'request'].every((key) =>
            Number.isInteger(
                value.identity &&
                    (value.identity as Record<string, unknown>)[key],
            ),
        )
    )
        return false
    const body = value.body
    switch (body.kind) {
        case 'ready':
        case 'dictionary':
            return true
        case 'ignored':
            return typeof body.ignored === 'string'
        case 'error':
            return typeof body.message === 'string'
        case 'diagnostics':
            return Array.isArray(body.findings) && body.findings.every(finding)
        default:
            return false
    }
}
export interface GrammarWorker {
    onmessage?: ((event: MessageEvent<unknown>) => void) | null
    onerror?: ((event: ErrorEvent) => void) | null
    onmessageerror?: ((event: MessageEvent<unknown>) => void) | null
    postMessage(request: WorkerRequest): void
    terminate(): void
}

export class HarperClient implements Analyzer {
    private worker: GrammarWorker
    private closed = false
    private pending?: {
        identity: Identity
        kind: RequestBody['kind']
        resolve: (result: WorkerResponse) => void
        reject: (error: Error) => void
        timer: ReturnType<typeof setTimeout>
    }
    private readonly onFailure?: (error: Error) => void
    constructor(
        worker: GrammarWorker = new Worker(
            new URL('./harper.worker.ts', import.meta.url),
            {
                type: 'module',
            },
        ),
        onFailure?: (error: Error) => void,
    ) {
        this.onFailure = onFailure
        this.worker = worker
        worker.onmessage = (event: MessageEvent<unknown>) => {
            const pending = this.pending
            if (!pending) {
                this.fail(new Error('Unexpected grammar response.'))
                return
            }
            if (
                !response(event.data) ||
                !sameIdentity(event.data.identity, pending.identity)
            ) {
                this.fail(new Error('Invalid grammar response.'))
                return
            }
            const body = event.data.body
            const expected = {
                setup: 'ready',
                lint: 'diagnostics',
                ignore: 'ignored',
                dictionary: 'dictionary',
            }[pending.kind]
            if (body.kind === 'error' || body.kind !== expected) {
                this.fail(
                    new Error(
                        body.kind === 'error'
                            ? body.message
                            : 'Invalid grammar response.',
                    ),
                )
                return
            }
            clearTimeout(pending.timer)
            this.pending = undefined
            pending.resolve(event.data)
        }
        worker.onerror = () =>
            this.fail(new Error('Local grammar worker stopped.'))
        worker.onmessageerror = () =>
            this.fail(new Error('Invalid grammar worker message.'))
    }
    request(identity: Identity, body: RequestBody): Promise<WorkerResponse> {
        if (this.closed || this.pending)
            return Promise.reject(
                new Error('Grammar worker is unavailable or busy.'),
            )
        return new Promise((resolve, reject) => {
            const timer = setTimeout(
                () => this.fail(new Error('Local grammar checking timed out.')),
                body.kind === 'setup' ? 10_000 : 5_000,
            )
            this.pending = { identity, kind: body.kind, resolve, reject, timer }
            try {
                this.worker.postMessage({ identity, body })
            } catch {
                this.fail(new Error('Could not contact local grammar worker.'))
            }
        })
    }
    private fail(error: Error, notify = true) {
        if (this.closed) return
        this.closed = true
        this.worker.terminate()
        const pending = this.pending
        this.pending = undefined
        if (pending) {
            clearTimeout(pending.timer)
            pending.reject(error)
        }
        if (notify) this.onFailure?.(error)
    }
    dispose() {
        this.fail(new Error('Grammar worker closed.'), false)
    }
}
