import { execFileSync, spawn } from 'node:child_process'
import {
    access,
    copyFile,
    mkdir,
    readdir,
    readFile,
    writeFile,
} from 'node:fs/promises'
import { constants } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { Browser, computeExecutablePath } from '@puppeteer/browsers'
import { chromeBuild, profiles } from '../lighthouse.config.mjs'
import { summarize } from './lighthouse_reports.mjs'

const root = fileURLToPath(new URL('../', import.meta.url))
const require = createRequire(import.meta.url)
const cli = require.resolve('@lhci/cli/src/cli.js')
const base = new URL(process.env.LOOTERN_TEST_URL ?? '')

if (base.hostname !== '127.0.0.1' || base.protocol !== 'http:') {
    throw new Error('Use pnpm test:performance with its owned loopback server.')
}

const url = base.href

const chromePath =
    process.env.CHROME_PATH ||
    computeExecutablePath({
        browser: Browser.CHROME,
        buildId: chromeBuild,
        cacheDir: path.join(root, '.tools/chrome'),
    })

await access(chromePath, constants.X_OK).catch(() => {
    throw new Error(
        'Pinned Chrome is missing. Run pnpm browser:install:chrome.',
    )
})

const chromeVersion = execFileSync(chromePath, ['--version'], {
    encoding: 'utf8',
    timeout: 10_000,
}).trim()

if (!chromeVersion.endsWith(` ${chromeBuild}`))
    throw new Error(`Expected Chrome ${chromeBuild}, got ${chromeVersion}`)

const output = path.join(
    root,
    'artifacts/lighthouse',
    new Date().toISOString().replaceAll(':', '-'),
)

await mkdir(output, { recursive: true })

await copyFile(
    process.env.LOOTERN_TEST_METADATA,
    path.join(output, 'build.json'),
)

await writeFile(
    path.join(output, 'metadata.json'),
    JSON.stringify(
        {
            chromeVersion,
            node: process.version,
            lhci: require('@lhci/cli/package.json').version,
            lighthouse: createRequire(cli)('lighthouse/package.json').version,
            runsPerProfile: 3,
            profiles,
            url,
            units: {
                score: '0-1',
                fcp: 'ms',
                lcp: 'ms',
                tbt: 'ms',
                cls: 'unitless',
            },
        },
        null,
        2,
    ),
)

console.log(`Local Lighthouse reports: ${path.relative(root, output)}`)

function collect(config, cwd) {
    // LHCI environment overrides and its upstream mock hook cannot replace local collection.
    const environment = Object.fromEntries(
        Object.entries(process.env).filter(
            ([key]) => !key.startsWith('LHCI_') && !key.startsWith('LHCITEST_'),
        ),
    )

    return new Promise((resolve, reject) => {
        const process = spawn(
            globalThis.process.execPath,
            [cli, 'collect', '--config', config],
            {
                cwd,
                stdio: 'inherit',
                env: { ...environment, CHROME_PATH: chromePath },
            },
        )

        process.on('error', reject)
        process.on('exit', (code, signal) =>
            code === 0
                ? resolve()
                : reject(new Error(`Lighthouse failed (${code ?? signal}).`)),
        )
    })
}

const summary = {}

for (const [profile, settings] of Object.entries(profiles)) {
    const directory = path.join(output, profile)
    await mkdir(directory)
    const config = path.join(directory, 'config.json')
    await writeFile(
        config,
        JSON.stringify(
            {
                ci: {
                    collect: {
                        url: [url],
                        numberOfRuns: 3,
                        chromePath,
                        settings,
                    },
                },
            },
            null,
            2,
        ),
    )
    // collect starts a fresh Chrome profile for every navigation. No upload/assert command.
    await collect(config, directory)
    const reportDir = path.join(directory, '.lighthouseci')
    const files = await readdir(reportDir)
    const reports = files.filter((name) => /^lhr-.*\.json$/.test(name))

    if (files.filter((name) => /^lhr-.*\.html$/.test(name)).length !== 3)
        throw new Error('Missing Lighthouse HTML reports.')
    summary[profile] = summarize(
        await Promise.all(
            reports.map(async (file) =>
                JSON.parse(await readFile(path.join(reportDir, file), 'utf8')),
            ),
        ),
        url,
    )
    await writeFile(
        path.join(output, 'summary.json'),
        JSON.stringify(summary, null, 2),
    )
    console.log(`${profile} medians: ${JSON.stringify(summary[profile])}`)
}

const state = await fetch(new URL('/__fixture/state', base)).then((response) =>
    response.json(),
)

if (JSON.stringify(state.calls) !== '[]')
    throw new Error(
        'Initial-page audits unexpectedly submitted a chat request.',
    )
