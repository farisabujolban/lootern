import assert from 'node:assert/strict'
import { test } from 'node:test'
import { summarize } from './lighthouse_reports.mjs'

const url = 'http://127.0.0.1:1234/'

function report(score) {
    return {
        finalDisplayedUrl: url,
        categories: { performance: { score } },
        audits: Object.fromEntries([
            ['first-contentful-paint', { numericValue: 200 }],
            ['largest-contentful-paint', { numericValue: 400 }],
            ['total-blocking-time', { numericValue: 0 }],
            ['cumulative-layout-shift', { numericValue: 0 }],
            ['network-requests', { details: { items: [{ url }] } }],
        ]),
    }
}

test('low scores remain advisory and medians retain individual measurements', () => {
    assert.deepEqual(
        summarize([report(0.1), report(0.2), report(0)], url).score,
        {
            values: [0.1, 0.2, 0],
            median: 0.1,
        },
    )
})

test('missing reports, failed navigation, runtime errors, and missing metrics fail', () => {
    assert.throws(() => summarize([report(1)], url), /three/)
    assert.throws(
        () =>
            summarize(
                [
                    report(1),
                    report(1),
                    { ...report(1), runtimeError: { code: 'NO_FCP' } },
                ],
                url,
            ),
        /collection failed/,
    )
    assert.throws(
        () =>
            summarize(
                [
                    report(1),
                    report(1),
                    {
                        ...report(1),
                        finalDisplayedUrl: 'chrome-error://chromewebdata/',
                    },
                ],
                url,
            ),
        /collection failed/,
    )
    assert.throws(
        () =>
            summarize(
                [report(1), report(1), { ...report(1), audits: {} }],
                url,
            ),
        /Missing\/invalid/,
    )
})

test('external requests fail collection validation', () => {
    const external = report(1)
    external.audits['network-requests'].details.items.push({
        url: 'https://example.com/provider',
    })
    assert.throws(
        () => summarize([report(1), report(1), external], url),
        /Unexpected external/,
    )
})
