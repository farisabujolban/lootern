import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { test } from 'node:test'

test('pnpm dev forwards both document smoke-test flags to the API', () => {
    const flags = {
        LOOTERN_DOCUMENT_RAG: 'true',
        LOOTERN_ANALYTICAL_TOOLS: 'true',
    }

    const output = execFileSync('pnpm', ['dev', '--dry=json'], {
        cwd: new URL('../', import.meta.url),
        encoding: 'utf8',
        env: { ...process.env, ...flags },
        timeout: 30_000,
    })

    const plan = JSON.parse(output)
    const apiDev = plan.tasks.find((task) => task.taskId === '@lootern/api#dev')
    assert.ok(apiDev, 'pnpm dev must include the API task')

    const forwarded = new Set(
        apiDev.environmentVariables.passthrough.map(
            (entry) => entry.split('=', 1)[0],
        ),
    )

    const missing = Object.keys(flags).filter((flag) => !forwarded.has(flag))
    assert.deepEqual(missing, [], 'Missing API dev environment flags')
})
