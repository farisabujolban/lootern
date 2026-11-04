import type {
    Analyzer,
    Identity,
    RequestBody,
    WorkerResponse,
    WorkerRequest,
} from './types'
import { sameIdentity } from './types'
import { z } from 'zod'

const integer = z.number().refine(Number.isInteger)

const responseSchema = z.object({
    identity: z.object({
        session: integer,
        revision: integer,
        generation: integer,
        request: integer,
    }),
    body: z.discriminatedUnion('kind', [
        z.object({ kind: z.literal('ready') }),
        z.object({ kind: z.literal('dictionary') }),
        z.object({ kind: z.literal('ignored'), ignored: z.string() }),
        z.object({ kind: z.literal('error'), message: z.string() }),
        z.object({
            kind: z.literal('diagnostics'),
            findings: z.array(
                z.object({
                    from: integer,
                    to: integer,
                    message: z.string(),
                    original: z.string(),
                    spelling: z.boolean(),
                    lintJSON: z.string(),
                    edits: z.array(
                        z.object({
                            from: integer,
                            to: integer,
                            insert: z.string(),
                        }),
                    ),
                }),
            ),
        }),
    ]),
})

function response(value: unknown): value is WorkerResponse {
    return responseSchema.safeParse(value).success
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
