import { spawnSync } from 'node:child_process'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import openapiTS, { astToString, COMMENT_HEADER } from 'openapi-typescript'

const root = fileURLToPath(new URL('../', import.meta.url))
const target = path.join(root, 'apps/web/src/generated/api.d.ts')
const webRequire = createRequire(path.join(root, 'apps/web/package.json'))
const mode = process.argv[2]
if (!['generate', 'check'].includes(mode)) {
    throw new Error('Usage: node scripts/api-types.mjs generate|check')
}

function run(command, args, cwd = root) {
    const result = spawnSync(command, args, { cwd, stdio: 'inherit' })
    if (result.error) throw result.error
    if (result.status !== 0)
        throw new Error(`${command} failed (${result.status ?? result.signal})`)
}

const temporary = await mkdtemp(path.join(tmpdir(), 'lootern-api-types-'))
try {
    const schema = path.join(temporary, 'openapi.json')
    const output = path.join(temporary, 'api.d.ts')
    run('uv', [
        'run',
        '--locked',
        'python',
        'scripts/export_openapi.py',
        schema,
    ])
    const ast = await openapiTS(pathToFileURL(schema), {
        arrayLength: true,
        defaultNonNullable: false,
    })
    await writeFile(output, COMMENT_HEADER + astToString(ast))
    // Resolve formatting as if this were the committed target, including .editorconfig.
    const formatted = spawnSync(
        process.execPath,
        [
            webRequire.resolve('prettier/bin/prettier.cjs'),
            '--stdin-filepath',
            target,
        ],
        {
            cwd: path.join(root, 'apps/web'),
            input: await readFile(output, 'utf8'),
            encoding: 'utf8',
        },
    )
    if (formatted.error) throw formatted.error
    if (formatted.status !== 0)
        throw new Error(formatted.stderr || 'Formatting failed.')
    const fresh = formatted.stdout
    if (mode === 'generate') {
        await mkdir(path.dirname(target), { recursive: true })
        await writeFile(target, fresh)
    } else {
        const committed = await readFile(target, 'utf8').catch((error) => {
            if (error.code !== 'ENOENT') throw error
            return null
        })
        if (committed !== fresh) {
            throw new Error(
                'API types are missing or stale. Run pnpm api:types:generate and commit the result.',
            )
        }
    }
} finally {
    await rm(temporary, { recursive: true, force: true })
}
