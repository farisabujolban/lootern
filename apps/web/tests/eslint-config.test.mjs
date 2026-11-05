import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import path from 'node:path'
import { test } from 'node:test'
import { ESLint } from 'eslint'

const webRoot = path.resolve(import.meta.dirname, '..')
const require = createRequire(import.meta.url)

const eslintCli = path.join(
    path.dirname(require.resolve('eslint/package.json')),
    'bin/eslint.js',
)

test('frontend checks reject unsafe types, Hooks, JSX, and Tailwind violations', async () => {
    const directories = []

    try {
        // Real files let the TypeScript project service check both source and tests.
        for (const parent of ['src', 'tests']) {
            const directory = await mkdtemp(
                path.join(webRoot, parent, 'eslint-check-'),
            )

            directories.push(directory)

            const fixtures = [
                {
                    name: 'unsafe.test.ts',
                    code: `export const answer: string = JSON.parse('null')`,
                    rule: '@typescript-eslint/no-unsafe-assignment',
                },
                {
                    name: 'hook.test.tsx',
                    code: `import { useState } from 'react'
export function Conditional({ enabled }: { enabled: boolean }) {
    if (enabled) useState(0)
    return null
}`,
                    rule: 'react-hooks/rules-of-hooks',
                },
                {
                    name: 'dependencies.test.tsx',
                    code: `import { useEffect } from 'react'
export function Effect({ message }: { message: string }) {
    useEffect(() => { document.title = message }, [])
    return null
}`,
                    rule: 'react-hooks/exhaustive-deps',
                },
                {
                    name: 'accessibility.test.tsx',
                    code: `export const image = <img src="/favicon.svg" />`,
                    rule: 'jsx-a11y/alt-text',
                },
                {
                    name: 'tailwind.test.tsx',
                    code: `export const panel = <div className="flex flex" />`,
                    rule: 'better-tailwindcss/no-duplicate-classes',
                },
            ]

            const paths = []

            for (const fixture of fixtures) {
                const file = path.join(directory, fixture.name)
                paths.push(file)
                await writeFile(file, fixture.code)
            }

            const result = spawnSync(
                process.execPath,
                [eslintCli, ...paths, '--format', 'json', '--max-warnings=0'],
                { cwd: webRoot, encoding: 'utf8' },
            )

            assert.equal(result.error, undefined)
            assert.equal(result.status, 1, result.stderr || result.stdout)
            const reports = JSON.parse(result.stdout)

            for (const [index, fixture] of fixtures.entries()) {
                const report = reports.find(
                    (item) => item.filePath === paths[index],
                )

                assert.ok(report, `No lint report for ${fixture.name}`)
                assert.equal(report.fatalErrorCount, 0)
                assert.ok(
                    report.messages.some(
                        (message) => message.ruleId === fixture.rule,
                    ),
                    `${parent}/${fixture.name} did not trigger ${fixture.rule}`,
                )
            }

            const validFile = path.join(directory, 'valid.test.tsx')
            await writeFile(
                validFile,
                `import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { TextInput } from '@/components/ui/text-input'
export function Valid() {
    const [text, setText] = useState('')
    return <form><span id="question-label">Question</span>
        <TextInput id="question" aria-labelledby="question-label" value={text} onChange={setText} />
        <Button type="submit">Send</Button></form>
}`,
            )
            const eslint = new ESLint({ cwd: webRoot })
            const [validReport] = await eslint.lintFiles([validFile])
            assert.deepEqual(validReport.messages, [])
        }

        const eslint = new ESLint({ cwd: webRoot })

        const [configReport] = await eslint.lintText('missingFunction()', {
            filePath: path.join(webRoot, 'example.config.mjs'),
        })

        assert.ok(
            configReport.messages.some(
                (message) => message.ruleId === 'no-undef',
            ),
        )

        for (const output of ['dist', 'coverage', 'src/generated']) {
            assert.equal(
                await eslint.isPathIgnored(
                    path.join(webRoot, output, 'output.ts'),
                ),
                true,
            )
        }
    } finally {
        await Promise.all(
            directories.map((directory) =>
                rm(directory, { recursive: true, force: true }),
            ),
        )
    }
})
