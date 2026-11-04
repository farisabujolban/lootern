import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'
import { profiles } from '../lighthouse.config.mjs'

// Resolve with the exact Lighthouse dependency that the pinned LHCI CLI runs.
const require = createRequire(import.meta.url)
const lhciRequire = createRequire(require.resolve('@lhci/cli/package.json'))

const { resolveSettings } = await import(
    pathToFileURL(
        lhciRequire.resolve('lighthouse/core/config/config-helpers.js'),
    ).href
)

test('desktop resolves to a desktop user agent with desktop dimensions', () => {
    const settings = resolveSettings(profiles.desktop)
    assert.equal(settings.formFactor, 'desktop')
    assert.equal(settings.screenEmulation.mobile, false)
    assert.equal(settings.screenEmulation.width, 1280)
    assert.equal(settings.screenEmulation.height, 800)
    assert.match(settings.emulatedUserAgent, /Macintosh/)
    assert.doesNotMatch(settings.emulatedUserAgent, /Android|Mobile/)
})

test('mobile retains its mobile user agent and dimensions', () => {
    const settings = resolveSettings(profiles.mobile)
    assert.equal(settings.formFactor, 'mobile')
    assert.equal(settings.screenEmulation.mobile, true)
    assert.equal(settings.screenEmulation.width, 375)
    assert.equal(settings.screenEmulation.height, 812)
    assert.match(settings.emulatedUserAgent, /Android.*Mobile/)
})
