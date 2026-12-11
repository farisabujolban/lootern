import { useEffect, useRef, useState } from 'react'
import {
    Attachment,
    AttachmentAction,
    AttachmentActions,
    AttachmentContent,
    AttachmentDescription,
    AttachmentTitle,
} from '@/components/ui/attachment'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { DocumentUploadError, uploadDocument } from './document-upload'

type SelectedFile = {
    id: string
    file: File
    state: 'idle' | 'uploading' | 'processing' | 'done' | 'error'
    message: string
    retry: boolean
}

function selected(file: File): SelectedFile {
    let error = ''

    if (!/\.(pdf|txt|md)$/i.test(file.name))
        error = 'Choose PDF, UTF-8 TXT, or Markdown.'
    else if (file.size === 0 || file.size > 25 * 1024 * 1024)
        error = 'Choose a nonempty file up to 25 MiB.'

    return {
        id: crypto.randomUUID(),
        file,
        state: error ? 'error' : 'idle',
        message: error || 'Ready to upload',
        retry: !error,
    }
}

export default function Documents({
    uploadFile = uploadDocument,
}: {
    uploadFile?: typeof uploadDocument
}) {
    const [files, setFiles] = useState<SelectedFile[]>([])
    const [busy, setBusy] = useState(false)
    const [notice, setNotice] = useState('')
    const controller = useRef<AbortController | null>(null)
    useEffect(() => () => controller.current?.abort(), [])

    function update(id: string, change: Partial<SelectedFile>) {
        setFiles((values) =>
            values.map((value) =>
                value.id === id ? { ...value, ...change } : value,
            ),
        )
    }

    async function upload() {
        if (busy) return
        setBusy(true)
        const active = new AbortController()
        controller.current = active

        for (const item of files.filter(
            (value) => value.retry && value.state !== 'done',
        )) {
            if (active.signal.aborted) break

            try {
                const result = await uploadFile(
                    item.file,
                    (state, percent) => {
                        update(item.id, {
                            state,
                            message:
                                state === 'processing'
                                    ? 'Scanning and processing. Waiting for indexing to finish.'
                                    : `Uploading · ${percent}%`,
                        })
                    },
                    active.signal,
                )

                update(item.id, {
                    state: 'done',
                    message: `Indexed successfully · ${result.pages} pages · ${result.chunks} chunks`,
                    retry: false,
                })
            } catch (error) {
                update(item.id, {
                    state: 'error',
                    message:
                        error instanceof Error
                            ? error.message
                            : 'Upload failed. Retry this file.',
                    retry:
                        !(error instanceof DocumentUploadError) ||
                        error.retryable,
                })
            }
        }

        controller.current = null
        setBusy(false)
    }

    return (
        <main className="mx-auto flex min-h-screen w-full max-w-3xl flex-col gap-6 px-6 py-12">
            <div className="space-y-3">
                <h1 className="text-3xl font-semibold">Upload documents</h1>
                <p className="text-sm text-muted-foreground">
                    Add documents for the assistant to search during regular
                    chat. Files become available after scanning, processing, and
                    indexing finish.
                </p>
            </div>
            <div className="space-y-3">
                <label htmlFor="document-files" className="text-sm font-medium">
                    Select documents
                </label>
                <Input
                    id="document-files"
                    type="file"
                    multiple
                    accept=".pdf,.txt,.md"
                    disabled={busy}
                    aria-describedby="document-limits"
                    onChange={(event) => {
                        const values = Array.from(event.target.files ?? [])
                        setFiles(values.slice(0, 10).map(selected))
                        setNotice(
                            values.length > 10
                                ? 'Select up to 10 files at a time. Only the first 10 were selected.'
                                : '',
                        )
                    }}
                />
                <p
                    id="document-limits"
                    className="text-sm text-muted-foreground"
                >
                    PDF, UTF-8 TXT, or Markdown. Up to 25 MiB and 300 pages per
                    file, 10 files per batch. Files upload one at a time.
                </p>
            </div>
            {notice && <p role="alert">{notice}</p>}
            <div className="space-y-3" aria-live="polite" aria-atomic="false">
                {files.map((item) => (
                    <Attachment
                        key={item.id}
                        state={item.state}
                        className="w-full"
                    >
                        <AttachmentContent>
                            <AttachmentTitle>{item.file.name}</AttachmentTitle>
                            <AttachmentDescription className="whitespace-normal">
                                {(item.file.size / 1024 / 1024).toFixed(2)} MiB
                                · {item.message}
                            </AttachmentDescription>
                        </AttachmentContent>
                        <AttachmentActions>
                            <AttachmentAction
                                size="sm"
                                aria-label={`Remove ${item.file.name}`}
                                disabled={busy}
                                onClick={() =>
                                    setFiles((values) =>
                                        values.filter(
                                            (value) => value.id !== item.id,
                                        ),
                                    )
                                }
                            >
                                Remove
                            </AttachmentAction>
                        </AttachmentActions>
                    </Attachment>
                ))}
            </div>
            <Button
                className="self-start"
                disabled={
                    busy ||
                    !files.some((item) => item.retry && item.state !== 'done')
                }
                onClick={() => void upload()}
            >
                {busy ? 'Uploading and processing…' : 'Upload selected files'}
            </Button>
        </main>
    )
}
