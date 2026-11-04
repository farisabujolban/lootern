import type { Dialect, LintConfig } from 'harper.js'

export type GrammarSettings = {
    enabled: boolean
    delayMs?: number
    dialect?: Dialect
    rules?: LintConfig
    allowDictionaryAdd?: boolean
    onEnabledChange?: (enabled: boolean) => void
}

export type GrammarStatus = {
    phase: 'off' | 'loading' | 'checking' | 'ready' | 'unavailable'
    count: number
    message?: string
}

export type Identity = {
    session: number
    revision: number
    generation: number
    request: number
}

type Edit = { from: number; to: number; insert: string }

export type Finding = {
    from: number
    to: number
    message: string
    original: string
    spelling: boolean
    lintJSON: string
    edits: Edit[]
}

export type RequestBody =
    | {
          kind: 'setup'
          dialect?: Dialect
          rules?: LintConfig
          words: string[]
          ignored: string
      }
    | { kind: 'lint'; text: string; parser: 'plaintext' | 'markdown' }
    | { kind: 'ignore'; text: string; lintJSON: string }
    | { kind: 'dictionary'; word: string }

export type WorkerRequest = { identity: Identity; body: RequestBody }

export type ResultBody =
    | { kind: 'ready' }
    | { kind: 'diagnostics'; findings: Finding[] }
    | { kind: 'ignored'; ignored: string }
    | { kind: 'dictionary' }
    | { kind: 'error'; message: string }

export type WorkerResponse = { identity: Identity; body: ResultBody }

export interface Analyzer {
    request(identity: Identity, body: RequestBody): Promise<WorkerResponse>
    dispose(): void
}

export function sameIdentity(a: Identity, b: Identity) {
    return (
        a.session === b.session &&
        a.revision === b.revision &&
        a.generation === b.generation &&
        a.request === b.request
    )
}

export function validWord(word: string) {
    return /^[\p{L}\p{M}]+(?:['’‐-][\p{L}\p{M}]+)*$/u.test(word)
}
