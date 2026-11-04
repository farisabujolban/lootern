// Backend regression tests supply real HTTP bodies to the current client parser.
import { readFileSync } from 'node:fs'
import { getConversation, sendMessage } from '../src/api.ts'

const input = JSON.parse(readFileSync(0, 'utf8'))

globalThis.fetch = async () => Response.json(input.response)

let chat

try {
    chat = await sendMessage(input.pending.message, input.handle, input.pending)
} catch (error) {
    chat = { error: error.message }
}

globalThis.fetch = async () => Response.json(input.snapshot)

const snapshot = await getConversation(input.handle)

process.stdout.write(JSON.stringify({ chat, snapshot }))
