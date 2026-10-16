// Compile-only contract checks, included by tsconfig and never executed by Vitest.
import type { operations } from '../src/generated/api'

type ChatRequest =
    operations['chat']['requestBody']['content']['application/json']
declare function acceptChatRequest(request: ChatRequest): void

acceptChatRequest({ message: 'Hello', history: [] })
acceptChatRequest({ message: 'Hello' })
// @ts-expect-error History must be empty when supplied.
acceptChatRequest({ message: 'Hello', history: [{}] })
