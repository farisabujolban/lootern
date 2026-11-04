import { afterEach, expect, test, vi } from 'vitest'
import { HarperClient } from '../src/lib/grammar/harper-client'
import type { Identity, WorkerResponse } from '../src/lib/grammar/types'
const identity: Identity = {
    session: 1,
    revision: 1,
    generation: 1,
    request: 1,
}
class WorkerStub {
    onmessage?: (event: MessageEvent<unknown>) => void
    onerror?: () => void
    onmessageerror?: () => void
    postMessage = vi.fn()
    terminate = vi.fn()
    message(data: WorkerResponse | null) {
        this.onmessage?.(new MessageEvent('message', { data }))
    }
}
afterEach(() => vi.useRealTimers())
function setup() {
    const worker = new WorkerStub(),
        failed = vi.fn()
    return {
        worker,
        failed,
        client: new HarperClient(worker, failed),
    }
}
test.each(['malformed', 'identity', 'body', 'error', 'messageerror'])(
    'closes and rejects requests after %s',
    async (kind) => {
        const { worker, client, failed } = setup()
        const promise = client.request(identity, {
            kind: 'lint',
            text: 'text',
            parser: 'plaintext',
        })
        const result = expect(promise).rejects.toThrow()
        if (kind === 'error') worker.onerror?.()
        else if (kind === 'messageerror') worker.onmessageerror?.()
        else
            worker.message(
                kind === 'malformed'
                    ? null
                    : {
                          identity: {
                              ...identity,
                              request: kind === 'identity' ? 2 : 1,
                          },
                          body: { kind: 'ready' },
                      },
            )
        await result
        expect(worker.terminate).toHaveBeenCalledOnce()
        expect(failed).toHaveBeenCalledOnce()
        await expect(
            client.request(identity, {
                kind: 'lint',
                text: '',
                parser: 'plaintext',
            }),
        ).rejects.toThrow()
    },
)
test.each(['setup', 'lint'] as const)(
    'bounds a never-resolving %s request',
    async (kind) => {
        vi.useFakeTimers()
        const { client, worker } = setup()
        const pending = client.request(
            identity,
            kind === 'setup'
                ? { kind, words: [], ignored: '' }
                : { kind, text: '', parser: 'plaintext' },
        )
        const rejection = expect(pending).rejects.toThrow('timed out')
        await vi.advanceTimersByTimeAsync(kind === 'setup' ? 10_000 : 5_000)
        await rejection
        expect(worker.terminate).toHaveBeenCalledOnce()
    },
)
test('idle crashes report unavailability and disposal rejects a pending request without failure notification', async () => {
    const first = setup()
    first.worker.onerror?.()
    expect(first.failed).toHaveBeenCalledOnce()
    const { client, worker, failed } = setup()
    const pending = client.request(identity, {
        kind: 'lint',
        text: '',
        parser: 'plaintext',
    })
    const rejection = expect(pending).rejects.toThrow('closed')
    client.dispose()
    await rejection
    expect(failed).not.toHaveBeenCalled()
    expect(worker.terminate).toHaveBeenCalledOnce()
})
