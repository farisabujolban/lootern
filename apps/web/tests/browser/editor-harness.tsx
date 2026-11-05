import { useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { LanguageDescription } from '@codemirror/language'
import { TextInput } from '../../src/components/ui/text-input'
import '../../src/index.css'

const javascript = LanguageDescription.of({
    name: 'JavaScript',
    alias: ['js'],
    load: () =>
        import('@codemirror/lang-javascript').then((module) =>
            module.javascript(),
        ),
})

const failedLanguage = LanguageDescription.of({
    name: 'Failed',
    load: () => Promise.reject(new Error('Synthetic language failure')),
})

function Harness() {
    const [value, setValue] = useState('')
    const [enabled, setEnabled] = useState(true)

    const [mode, setMode] = useState(
        new URLSearchParams(location.search).get('mode') ?? 'plain',
    )

    const [second, setSecond] = useState('')

    const inputMode = useMemo(
        () =>
            mode === 'markdown'
                ? { kind: 'markdown' as const, codeLanguages: [javascript] }
                : mode === 'code' || mode === 'failed'
                  ? {
                        kind: 'code' as const,
                        language:
                            mode === 'failed' ? failedLanguage : javascript,
                    }
                  : { kind: 'plain' as const },
        [mode],
    )

    return (
        <main className="mx-auto max-w-3xl p-4">
            <h1>Reusable editor fixture</h1>
            <label>
                Editor mode{' '}
                <select
                    value={mode}
                    onChange={(event) => setMode(event.target.value)}
                >
                    <option value="plain">Plain</option>
                    <option value="code">Code</option>
                    <option value="markdown">Markdown</option>
                    <option value="failed">Failed language</option>
                </select>
            </label>
            <TextInput
                aria-label="Example input"
                value={value}
                onChange={setValue}
                maxLength={4000}
                mode={inputMode}
                grammar={{ enabled, onEnabledChange: setEnabled }}
            />
            <button type="button" onClick={() => setValue('')}>
                Clear externally
            </button>
            <TextInput
                aria-label="Second input"
                value={second}
                onChange={setSecond}
                grammar={{ enabled: true, onEnabledChange: () => {} }}
            />
        </main>
    )
}

createRoot(document.getElementById('root')!).render(<Harness />)
