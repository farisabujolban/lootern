import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'
import { mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { test } from 'node:test'

const root = path.resolve(import.meta.dirname, '..')
const cli = path.join(root, 'node_modules/oxlint/bin/oxlint')

test('anti-slop rejects assertions and runtime narrowing while accepting typed code', async () => {
    const directory = await mkdtemp(path.join(root, 'scripts/oxlint-probe-'))

    try {
        const valid = path.join(directory, 'valid.ts')
        const invalid = path.join(directory, 'invalid.ts')
        await writeFile(
            valid,
            'export const identity = (value: string): string => value\n',
        )
        await writeFile(
            invalid,
            'export const narrow = (value: unknown): string => typeof value === "string" ? value : String(value as string)\n',
        )

        const run = (file) =>
            spawnSync(
                process.execPath,
                [
                    cli,
                    '--config',
                    'oxlint.anti-slop.json',
                    '--format=json',
                    file,
                ],
                {
                    cwd: root,
                    encoding: 'utf8',
                    timeout: 30_000,
                },
            )

        const accepted = run(valid)
        assert.equal(accepted.status, 0, accepted.stderr || accepted.stdout)
        const rejected = run(invalid)
        assert.equal(rejected.status, 1, rejected.stderr || rejected.stdout)

        const codes = JSON.parse(rejected.stdout).diagnostics.map(
            (item) => item.code,
        )

        for (const rule of [
            'no-unknown-parameters',
            'no-runtime-typeof',
            'require-safety-comment-for-type-assertion',
        ]) {
            assert.ok(
                codes.includes(`anti-slop(${rule})`),
                JSON.stringify(codes),
            )
        }

        const config = JSON.parse(
            await readFile(path.join(root, 'oxlint.anti-slop.json'), 'utf8'),
        )

        assert.equal(Object.keys(config.rules).length, 19)
        assert.ok(
            Object.values(config.rules).every(
                (severity) => severity === 'error',
            ),
        )
        assert.ok(config.ignorePatterns.includes('apps/web/src/generated/**'))
        assert.ok(config.ignorePatterns.includes('tools/oxlint/anti-slop/**'))
    } finally {
        await rm(directory, { recursive: true, force: true })
    }
})

test('React Doctor resolves its compatible Oxlint independently of the root tool', async () => {
    const doctor = path.join(
        root,
        'apps/web/node_modules/react-doctor/package.json',
    )

    const doctorManifest = JSON.parse(await readFile(doctor, 'utf8'))
    const requireFromDoctor = createRequire(await realpath(doctor))
    const doctorOxlint = requireFromDoctor('oxlint/package.json')

    const rootOxlint = JSON.parse(
        await readFile(
            path.join(root, 'node_modules/oxlint/package.json'),
            'utf8',
        ),
    )

    assert.equal(rootOxlint.version, '1.90.0')
    assert.equal(doctorManifest.dependencies.oxlint, '>=1.81.0 <1.82.0')
    assert.match(doctorOxlint.version, /^1\.81\./)
    assert.notEqual(doctorOxlint.version, rootOxlint.version)
})
