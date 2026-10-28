// Compile-only contract checks, included by tsconfig and never executed by Vitest.
import type { operations } from '../src/generated/api'

type ChatRequest =
    operations['chat']['requestBody']['content']['application/json']
declare function acceptChatRequest(request: ChatRequest): void

acceptChatRequest({ message: 'Hello', history: [] })
acceptChatRequest({ message: 'Hello' })
// @ts-expect-error History must be empty when supplied.
acceptChatRequest({ message: 'Hello', history: [{}] })

acceptChatRequest({
    message: 'Follow up',
    conversation_id: 'chat',
    submission_id: 'submission',
    expected_revision: 0,
})
// @ts-expect-error All conversation fields are required together.
acceptChatRequest({ message: 'Follow up', conversation_id: 'chat' })
acceptChatRequest({
    message: 'Follow up',
    conversation_id: 'chat',
    submission_id: 'submission',
    // @ts-expect-error Revisions must be numbers.
    expected_revision: '0',
})

// @ts-expect-error Explicit null conversation fields are not a stateless request.
acceptChatRequest({ message: 'Hello', conversation_id: null })
