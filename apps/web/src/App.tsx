import { useState } from 'react'
import type { FormEvent } from 'react'
import { sendMessage } from './api'
import type { ChatResponse } from './api'

export default function App() {
  const [message, setMessage] = useState('What tables and columns are available?')
  const [result, setResult] = useState<ChatResponse | null>(null)
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending || !message.trim()) return
    setPending(true)
    setError('')
    setResult(null)
    try {
      setResult(await sendMessage(message.trim()))
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The request failed.')
    } finally {
      setPending(false)
    }
  }

  return (
    <main>
      <header>
        <a className="brand" href="/">lootern<span>.</span></a>
        <span className="badge">Synthetic data</span>
      </header>
      <section className="intro">
        <p className="eyebrow">INTEGRATION PROOF OF CONCEPT</p>
        <h1>A first look inside<br />your database.</h1>
        <p>Ask about the available tables and columns. One agent, one schema tool,
          and a real PostgreSQL connection.</p>
      </section>
      <form onSubmit={submit}>
        <label htmlFor="message">Your question</label>
        <textarea id="message" value={message} maxLength={4000} rows={3}
          onChange={event => setMessage(event.target.value)} disabled={pending} required />
        <div className="form-footer">
          <span>LangChain + Gemini</span>
          <button disabled={pending || !message.trim()} type="submit">
            {pending ? 'Reading schema…' : 'Ask Lootern'}
          </button>
        </div>
      </form>
      <section className="result" aria-live="polite" aria-busy={pending}>
        {pending && <p className="muted">The agent is checking the database structure.</p>}
        {error && <p role="alert" className="error">{error} You can send your question again.</p>}
        {result && <>
          <h2>Schema answer</h2>
          <div className="answer">{result.answer}</div>
          {result.limitations.map(item => <p className="limitation" key={item}>{item}</p>)}
        </>}
      </section>
      <footer>No March catalog is loaded. This page inspects a disposable fixture schema.</footer>
    </main>
  )
}
