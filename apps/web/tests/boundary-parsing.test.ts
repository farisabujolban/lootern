import { afterEach, expect, test, vi } from 'vitest'
import { parseSnapshot, sendMessage } from '../src/api'
import { parsePending } from '../src/clarification-contract'
import { pending, waiting } from './clarification-fixtures'

afterEach(() => vi.unstubAllGlobals())

const answer = { request_id: 'request-1', answer: 'Answer', limitations: [] }

const table = {
    id: 'games',
    columns: [{ key: 'score', label: 'Score', format: 'number' }],
    rows: [{ score: 1 }],
    metadata: { query_truncated: false },
}

test('parses an independent answer with omitted optional collections', async () => {
    vi.stubGlobal(
        'fetch',
        vi.fn<typeof fetch>().mockResolvedValue(Response.json(answer)),
    )
    await expect(sendMessage('Question')).resolves.toEqual({
        ...answer,
        tool_calls: [],
        tables: [],
    })
})

test('normalizes nullish clarification defaults and counts Unicode code points', () => {
    const parsed = parsePending({
        ...pending,
        questions: [
            {
                id: 'details',
                kind: 'freeform',
                prompt: '😀'.repeat(1000),
                choices: null,
                min_selections: null,
            },
        ],
    })

    expect(parsed.questions[0]).toMatchObject({
        choices: [],
        min_selections: 1,
        max_selections: 1,
        required: true,
        allow_skip: false,
    })
    expect(() =>
        parsePending({
            ...parsed,
            questions: [{ ...parsed.questions[0], prompt: '😀'.repeat(1001) }],
        }),
    ).toThrow()
})

test.each([
    { questions: [] },
    { questions: Array(9).fill(pending.questions[0]) },
    { questions: [pending.questions[0], pending.questions[0]] },
    {
        questions: [
            {
                ...pending.questions[0],
                choices: [
                    { id: 'same', label: 'A' },
                    { id: 'same', label: 'B' },
                ],
            },
        ],
    },
    { questions: [{ ...pending.questions[0], required: null }] },
    { questions: [{ ...pending.questions[0], allow_skip: true }] },
    { questions: [{ ...pending.questions[0], max_selections: 2 }] },
    { expires_at: 'invalid' },
    { round: 4 },
])('rejects malformed clarification fields %j', (fields) => {
    expect(() => parsePending({ ...pending, ...fields })).toThrow()
})

test('rejects a clarification exceeding its normalized UTF-8 byte budget', () => {
    const questions = Array.from({ length: 8 }, (_, index) => ({
        id: `q${index}`,
        kind: 'freeform',
        prompt: '😀'.repeat(1000),
    }))

    expect(() => parsePending({ ...pending, questions })).toThrow()
})

test.each([
    { revision: -1 },
    { revision: Number.MAX_SAFE_INTEGER + 1 },
    { turns: Array(11).fill({}) },
    { attempt: { ...waiting.attempt, clarification: null } },
    { attempt: { ...waiting.attempt, continuation_status: 'active' } },
])('rejects malformed snapshot fields %j', (fields) => {
    expect(() => parseSnapshot({ ...waiting, ...fields })).toThrow()
})

test.each([
    { rows: [{ score: '1' }] },
    { rows: [{ score: 1, extra: 2 }] },
    { rows: [{ score: Number.MAX_SAFE_INTEGER + 1 }] },
    { columns: [{ ...table.columns[0], extra: true }] },
    { columns: [table.columns[0], table.columns[0]] },
])('rejects invalid table fields %j', async (fields) => {
    vi.stubGlobal(
        'fetch',
        vi
            .fn<typeof fetch>()
            .mockResolvedValue(
                Response.json({ ...answer, tables: [{ ...table, ...fields }] }),
            ),
    )
    await expect(sendMessage('Question')).rejects.toThrow()
})

test('counts table bytes before discarding unknown fields', async () => {
    vi.stubGlobal(
        'fetch',
        vi.fn<typeof fetch>().mockResolvedValue(
            Response.json({
                ...answer,
                tables: [{ ...table, extra: 'x'.repeat(65536) }],
            }),
        ),
    )
    await expect(sendMessage('Question')).rejects.toThrow()
})
