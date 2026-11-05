import { defineConfig } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { z } from 'zod'

const buildMetadata = z.object({
    commit: z.string(),
    dirty: z.boolean(),
    buildSha256: z.string(),
    machine: z.string(),
    platform: z.string(),
    architecture: z.string(),
    cpuCount: z.number().int().nullable(),
    python: z.string(),
})

export default defineConfig({
    metadata: process.env.LOOTERN_TEST_METADATA
        ? buildMetadata.parse(
              JSON.parse(
                  readFileSync(process.env.LOOTERN_TEST_METADATA, 'utf8'),
              ),
          )
        : {},
    testDir: './tests/browser',
    testMatch: '**/*.spec.ts',
    workers: 1,
    fullyParallel: false,
    retries: 0,
    timeout: 45_000,
    globalTimeout: 540_000,
    expect: { timeout: 5_000 },
    reporter: [['list'], ['html', { open: 'never' }]],
    outputDir: 'test-results',
    use: {
        baseURL: process.env.LOOTERN_TEST_URL,
        browserName: 'chromium',
        locale: 'en-US',
        timezoneId: 'UTC',
        serviceWorkers: 'block',
        actionTimeout: 5_000,
        navigationTimeout: 10_000,
        trace: 'retain-on-failure',
        screenshot: 'only-on-failure',
    },
    projects: [
        { name: 'desktop', use: { viewport: { width: 1280, height: 800 } } },
        {
            name: 'narrow',
            use: {
                viewport: { width: 375, height: 812 },
                hasTouch: true,
                isMobile: true,
            },
        },
    ],
})
