// Match only the API's general catalog caveats. Keep unfamiliar warnings on answers.
const generalDataLimitations = new Set([
    'Results describe only loaded catalog data; empty results do not establish absence from Steam.',
    'NULL means unknown, not zero. Snapshot values do not establish historical trends or observation dates.',
    'Price currency and free-to-play definitions are unresolved; DLC, derived ranking and similarity are unsupported.',
])

export function isGeneralDataLimitation(item: string) {
    return generalDataLimitations.has(item)
}

export function DataNotes({ limitations }: { limitations: string[] }) {
    const notes = [...new Set(limitations.filter(isGeneralDataLimitation))]

    if (!notes.length) return null

    return (
        <details className="mb-3 shrink-0 text-sm text-muted-foreground">
            <summary className="w-fit cursor-pointer rounded-sm focus-visible:outline-2 focus-visible:outline-ring">
                About this data
            </summary>
            <div
                className="mt-2 max-h-32 overflow-y-auto rounded-sm focus-visible:outline-2 focus-visible:outline-ring"
                role="region"
                aria-label="Data limitations"
                // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Keyboard users need to scroll the bounded notes region.
                tabIndex={0}
            >
                <ul className="list-disc space-y-2 pr-2 pl-5">
                    {notes.map((note) => (
                        <li key={note}>{note}</li>
                    ))}
                </ul>
            </div>
        </details>
    )
}
