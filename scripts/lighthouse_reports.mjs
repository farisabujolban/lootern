const metrics = {
    score: (report) => report.categories?.performance?.score,
    fcp: (report) => report.audits?.['first-contentful-paint']?.numericValue,
    lcp: (report) => report.audits?.['largest-contentful-paint']?.numericValue,
    tbt: (report) => report.audits?.['total-blocking-time']?.numericValue,
    cls: (report) => report.audits?.['cumulative-layout-shift']?.numericValue,
}

export function summarize(reports, url) {
    if (reports.length !== 3)
        throw new Error('Expected three Lighthouse reports per profile.')

    for (const report of reports) {
        if (report.runtimeError || report.finalDisplayedUrl !== url) {
            throw new Error(
                `Lighthouse collection failed: ${JSON.stringify(report.runtimeError ?? report.finalDisplayedUrl)}`,
            )
        }

        const errors = Object.entries(report.audits ?? {}).filter(
            ([, audit]) => audit.errorMessage,
        )

        if (errors.length)
            throw new Error(
                `Lighthouse audit errors: ${JSON.stringify(errors.map(([id, audit]) => [id, audit.errorMessage]))}`,
            )

        for (const item of report.audits?.['network-requests']?.details
            ?.items ?? []) {
            if (
                /^https?:/.test(item.url) &&
                new URL(item.url).origin !== new URL(url).origin
            ) {
                throw new Error(
                    `Unexpected external audit request: ${item.url}`,
                )
            }
        }
    }

    return Object.fromEntries(
        Object.entries(metrics).map(([name, read]) => {
            const values = reports.map(read)

            if (values.some((value) => !Number.isFinite(value) || value < 0)) {
                throw new Error(`Missing/invalid Lighthouse metric: ${name}`)
            }

            return [
                name,
                { values, median: [...values].sort((a, b) => a - b)[1] },
            ]
        }),
    )
}
