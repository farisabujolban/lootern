// Python contract tests invoke the real browser parser with Python HTTP payloads.
import { readFileSync } from 'node:fs'
import { getConversation, sendMessage } from '../src/api.ts'

const input = JSON.parse(readFileSync(0, 'utf8'))
const bytes = new TextEncoder().encode(JSON.stringify(input.tables)).length
const accepted = []

for (const [read, body] of [
    [() => sendMessage('Show data'), input.response],
    [() => getConversation(input.handle), input.snapshot],
]) {
    if (body === undefined) continue
    globalThis.fetch = async () => new Response(JSON.stringify(body))

    try {
        const parsed = await read()
        accepted.push(
            JSON.stringify(parsed.tables ?? parsed.turns[0].tables) ===
                JSON.stringify(input.tables),
        )
    } catch {
        accepted.push(false)
    }
}

process.stdout.write(JSON.stringify({ bytes, accepted }))
