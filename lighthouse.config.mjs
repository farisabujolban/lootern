export const chromeBuild = '155.0.8059.84'

const common = {
    onlyCategories: ['performance'],
    // Select the user agent matching each profile's formFactor.
    emulatedUserAgent: true,
    locale: 'en-US',
    throttlingMethod: 'simulate',
    disableStorageReset: false,
    maxWaitForLoad: 30_000,
    chromeFlags: '--headless --lang=en-US',
}

export const profiles = {
    mobile: {
        ...common,
        formFactor: 'mobile',
        screenEmulation: {
            mobile: true,
            width: 375,
            height: 812,
            deviceScaleFactor: 1,
            disabled: false,
        },
        throttling: {
            rttMs: 150,
            throughputKbps: 1638.4,
            cpuSlowdownMultiplier: 4,
            requestLatencyMs: 562.5,
            downloadThroughputKbps: 1474.56,
            uploadThroughputKbps: 675,
        },
    },
    desktop: {
        ...common,
        formFactor: 'desktop',
        screenEmulation: {
            mobile: false,
            width: 1280,
            height: 800,
            deviceScaleFactor: 1,
            disabled: false,
        },
        throttling: {
            rttMs: 40,
            throughputKbps: 10240,
            cpuSlowdownMultiplier: 1,
            requestLatencyMs: 0,
            downloadThroughputKbps: 0,
            uploadThroughputKbps: 0,
        },
    },
}
