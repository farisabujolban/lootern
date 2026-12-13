export function VoiceIcon({
    kind,
}: {
    kind: 'mic' | 'speaker' | 'stop' | 'close'
}) {
    return (
        <svg
            aria-hidden="true"
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
        >
            {kind === 'mic' && (
                <path d="M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3" />
            )}
            {kind === 'speaker' && (
                <path d="M11 4 6 9H3v6h3l5 5zm4 5a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12" />
            )}
            {kind === 'close' && <path d="m6 6 12 12M18 6 6 18" />}
            {kind === 'stop' && (
                <rect x="6" y="6" width="12" height="12" rx="2" />
            )}
        </svg>
    )
}
