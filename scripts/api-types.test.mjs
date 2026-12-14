import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import {
    cp,
    mkdir,
    mkdtemp,
    readFile,
    readdir,
    rm,
    symlink,
    writeFile,
} from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { test } from 'node:test'

const root = path.resolve(import.meta.dirname, '..')

test('generation is deterministic, checks never write, and contract changes fail at frontend boundaries', async () => {
    const temporary = await mkdtemp(
        path.join(tmpdir(), 'lootern-contract-probe-'),
    )

    const fixture = path.join(temporary, 'repo')
    const scratch = path.join(temporary, 'scratch')

    const env = Object.fromEntries(
        Object.entries(process.env).filter(
            ([key]) =>
                !/^(CHAT_|POSTGRES_|LOOTERN_READER_|GOOGLE_API_KEY$|GEMINI_API_KEY$|LOOTERN_REQUIRE_WEB_BUILD$)/.test(
                    key,
                ),
        ),
    )

    Object.assign(env, {
        UV_NO_SYNC: '1',
        TMPDIR: scratch,
        LOOTERN_REQUIRE_WEB_BUILD: '0',
    })

    try {
        await mkdir(scratch)
        await cp(root, fixture, {
            recursive: true,
            filter: (file) =>
                ![
                    '.git',
                    '.venv',
                    '.tools',
                    '__pycache__',
                    '.env',
                    'node_modules',
                    'dist',
                    'coverage',
                    'data',
                    '.turbo',
                    '.mypy_cache',
                    '.pytest_cache',
                    '.ruff_cache',
                    'artifacts',
                    'playwright-report',
                    'test-results',
                ].includes(path.basename(file)),
        })
        await symlink(path.join(root, '.venv'), path.join(fixture, '.venv'))
        // pnpm writes task state here and requires a real container directory.
        const rootModules = path.join(fixture, 'node_modules')
        await mkdir(rootModules)

        for (const item of await readdir(path.join(root, 'node_modules'))) {
            if (!item.startsWith('.') || ['.bin', '.pnpm'].includes(item))
                await symlink(
                    path.join(root, 'node_modules', item),
                    path.join(rootModules, item),
                )
        }

        const webModules = path.join(fixture, 'apps/web/node_modules')
        await mkdir(webModules)

        for (const item of await readdir(
            path.join(root, 'apps/web/node_modules'),
        )) {
            if (item !== '.tmp')
                await symlink(
                    path.join(root, 'apps/web/node_modules', item),
                    path.join(webModules, item),
                )
        }

        const target = path.join(fixture, 'apps/web/src/generated/api.d.ts')
        const contracts = path.join(fixture, 'apps/api/app/contracts.py')
        const api = path.join(fixture, 'apps/web/src/api.ts')

        const typecheck = path.join(
            fixture,
            'apps/web/tests/api-types.typecheck.ts',
        )

        // Contract mutations target application boundaries and dedicated type assertions.
        // Component test fixtures still use the real, unmodified response contract.
        const appConfig = path.join(fixture, 'apps/web/tsconfig.app.json')
        await writeFile(
            appConfig,
            (await readFile(appConfig, 'utf8')).replace(
                '"include": ["src", "tests"]',
                '"include": ["src", "tests/api-types.typecheck.ts"]',
            ),
        )
        const baselineContracts = await readFile(contracts, 'utf8')

        function run(command, args) {
            const result = spawnSync(command, args, {
                cwd: fixture,
                env,
                encoding: 'utf8',
                timeout: 60_000,
            })

            assert.equal(result.error, undefined)

            return {
                status: result.status,
                output: result.stdout + result.stderr,
            }
        }

        async function generate(mode, expected) {
            const result = run(process.execPath, [
                'scripts/api-types.mjs',
                mode,
            ])

            assert.equal(result.status, expected, result.output)
            assert.deepEqual(
                (await readdir(scratch)).filter((name) =>
                    name.startsWith('lootern-api-types-'),
                ),
                [],
                'Temporary generation files leaked',
            )
        }

        function compile(expected, diagnostic = '') {
            const result = run('pnpm', [
                '--filter',
                '@lootern/web',
                'exec',
                'tsc',
                '--project',
                'tsconfig.app.json',
                '--incremental',
                'false',
                '--pretty',
                'false',
            ])

            assert.equal(result.status, expected, result.output)
            assert.ok(result.output.includes(diagnostic), result.output)
        }

        await generate('check', 0)
        const baseline = await readFile(target, 'utf8')
        await generate('generate', 0)
        assert.equal(await readFile(target, 'utf8'), baseline)
        await generate('generate', 0)
        assert.equal(await readFile(target, 'utf8'), baseline)
        compile(0)
        await rm(target)
        await generate('check', 1)
        await assert.rejects(readFile(target), { code: 'ENOENT' })
        await generate('generate', 0)
        await writeFile(target, baseline + '\n')
        await generate('check', 1)
        assert.equal(await readFile(target, 'utf8'), baseline + '\n')
        await writeFile(target, baseline)
        await writeFile(
            contracts,
            baselineContracts.replace(
                '    message: str = Field',
                '    locale: str\n    message: str = Field',
            ),
        )
        await generate('check', 1)
        assert.equal(await readFile(target, 'utf8'), baseline)
        await generate('generate', 0)
        await generate('check', 0)
        // Keep the empty-history assertions valid while isolating outgoing construction.
        await writeFile(
            typecheck,
            (await readFile(typecheck, 'utf8'))
                .replaceAll(
                    "message: 'Hello'",
                    "message: 'Hello', locale: 'en'",
                )
                .replaceAll(
                    "message: 'Follow up'",
                    "message: 'Follow up', locale: 'en'",
                ),
        )
        compile(1, 'src/api.ts')

        const outgoingFailure = run('pnpm', [
            '--filter',
            '@lootern/web',
            'exec',
            'tsc',
            '--project',
            'tsconfig.app.json',
            '--incremental',
            'false',
            '--pretty',
            'false',
        ])

        assert.match(outgoingFailure.output, /locale.*missing|missing.*locale/)
        await writeFile(
            api,
            (await readFile(api, 'utf8'))
                .replace(
                    '{ message, history: [], ...thinking }',
                    "{ message, history: [], ...thinking, locale: 'en' }",
                )
                .replace(
                    'conversation_id: handle.conversation_id,',
                    "locale: 'en', conversation_id: handle.conversation_id,",
                ),
        )
        compile(0)
        await writeFile(
            contracts,
            (await readFile(contracts, 'utf8')).replace(
                'class ChatResponse(BaseModel):',
                'class ChatResponse(BaseModel):\n    evidence: str',
            ),
        )
        await generate('generate', 0)
        await generate('check', 0)

        const responseFailure = run('pnpm', [
            '--filter',
            '@lootern/web',
            'exec',
            'tsc',
            '--project',
            'tsconfig.app.json',
            '--incremental',
            'false',
            '--pretty',
            'false',
        ])

        assert.equal(responseFailure.status, 1, responseFailure.output)
        assert.match(
            responseFailure.output,
            /src\/api.ts\(\d+,\d+\)[\s\S]*Property 'evidence' is missing/,
        )
        await writeFile(
            api,
            (await readFile(api, 'utf8')).replace(
                'answer: z.string(),',
                'answer: z.string(),\n    evidence: z.string(),',
            ),
        )
        compile(0)
        const generated = await readFile(target, 'utf8')
        await writeFile(
            path.join(fixture, 'scripts/export_openapi.py'),
            'raise RuntimeError("Export probe failure")\n',
        )
        await generate('check', 1)
        assert.equal(await readFile(target, 'utf8'), generated)

        const manifest = JSON.parse(
            await readFile(path.join(root, 'package.json'), 'utf8'),
        )

        assert.match(manifest.scripts.check, /^pnpm api:types:check && /)
        assert.ok(manifest.scripts.check.endsWith('turbo run check'))
    } finally {
        await rm(temporary, { recursive: true, force: true })
    }
})
