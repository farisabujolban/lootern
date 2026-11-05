import { Browser, install } from '@puppeteer/browsers'
import { chromeBuild } from '../lighthouse.config.mjs'
import { fileURLToPath } from 'node:url'

const result = await install({
    browser: Browser.CHROME,
    buildId: chromeBuild,
    cacheDir: fileURLToPath(new URL('../.tools/chrome', import.meta.url)),
})

console.log(`Chrome for Testing ${chromeBuild}: ${result.executablePath}`)
