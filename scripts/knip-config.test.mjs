import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { test } from 'node:test'

const root = path.resolve(import.meta.dirname, '..')
const web = path.join(root, 'apps/web')
const cli = path.join(root, 'node_modules/knip/bin/knip.js')

function scan() {
    const result = spawnSync(process.execPath, [cli, '--reporter', 'json'], {
        cwd: root,
        encoding: 'utf8',
        timeout: 60_000,
    })

    assert.equal(result.error, undefined)
    assert.ok([0, 1].includes(result.status), result.stderr || result.stdout)

    return { status: result.status, ...JSON.parse(result.stdout) }
}

test('Knip covers app, tooling, and test entries and rejects unused code and broken imports', async () => {
    const clean = scan()
    assert.equal(clean.status, 0, JSON.stringify(clean.issues))
    assert.deepEqual(clean.issues, [])

    const directories = []

    try {
        const source = await mkdtemp(path.join(web, 'src/knip-check-'))
        directories.push(source)
        const tests = await mkdtemp(path.join(web, 'tests/knip-check-'))
        directories.push(tests)

        const relativeSource = path
            .relative(tests, source)
            .split(path.sep)
            .join('/')

        await writeFile(
            path.join(source, 'orphan.ts'),
            'export const orphan = 1\n',
        )
        await writeFile(
            path.join(source, 'reachable.ts'),
            'export const usedByTest = 1\nexport const unusedExport = 2\nexport type UnusedType = string\n',
        )
        await writeFile(
            path.join(tests, 'entry.test.mjs'),
            `import { usedByTest } from '${relativeSource}/reachable.ts'
import 'lootern-knip-missing-package'
import './missing-relative.js'
console.log(usedByTest)
`,
        )
        const result = scan()
        assert.equal(result.status, 1)

        const relative = (file) =>
            path.relative(root, file).split(path.sep).join('/')

        const helper = result.issues.find(
            (issue) =>
                issue.file === relative(path.join(source, 'reachable.ts')),
        )

        assert.ok(helper, JSON.stringify(result))
        assert.deepEqual(
            helper.exports.map((item) => item.name),
            ['unusedExport'],
        )
        assert.deepEqual(
            helper.types.map((item) => item.name),
            ['UnusedType'],
        )
        assert.ok(
            result.issues.some(
                (issue) =>
                    issue.file === relative(path.join(source, 'orphan.ts')) &&
                    issue.files.length > 0,
            ),
            'Missing unused-file report',
        )

        const entry = result.issues.find(
            (issue) =>
                issue.file === relative(path.join(tests, 'entry.test.mjs')),
        )

        assert.ok(entry, 'Test entry was not analyzed')
        assert.ok(
            entry.unlisted.some(
                (item) => item.name === 'lootern-knip-missing-package',
            ),
        )
        assert.ok(
            entry.unresolved.some(
                (item) => item.name === './missing-relative.js',
            ),
        )
    } finally {
        await Promise.all(
            directories.map((directory) =>
                rm(directory, { recursive: true, force: true }),
            ),
        )
    }
})
