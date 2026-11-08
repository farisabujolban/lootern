import { z } from 'zod'
import type { operations } from './generated/api'

export type DocumentUploaded =
    operations['uploadDocument']['responses'][201]['content']['application/json']

export class DocumentUploadError extends Error {
    readonly retryable: boolean

    constructor(message: string, retryable: boolean) {
        super(message)
        this.retryable = retryable
    }
}

const uploadedSchema = z.object({
    document_id: z.string().regex(/^[a-f0-9]{64}$/),
    status: z.literal('indexed'),
    pages: z.number().int().min(1).max(300),
    chunks: z.number().int().min(1).max(10000),
})

const uploadErrorSchema = z.object({
    error: z.object({
        message: z.string(),
        retryable: z.boolean().optional().catch(undefined),
    }),
})

export function uploadDocument(
    file: File,
    progress: (state: 'uploading' | 'processing', percent: number) => void,
    signal: AbortSignal,
): Promise<DocumentUploaded> {
    return new Promise((resolve, reject) => {
        const request = new XMLHttpRequest()
        request.open('POST', '/api/documents/upload')
        request.timeout = 250_000
        const abort = () => request.abort()
        signal.addEventListener('abort', abort, { once: true })

        const fail = (message: string, retryable = true) =>
            reject(new DocumentUploadError(message, retryable))

        request.onloadend = () => signal.removeEventListener('abort', abort)
        request.upload.onprogress = (event) => {
            if (event.lengthComputable) {
                progress(
                    'uploading',
                    Math.round((event.loaded / event.total) * 100),
                )
            }
        }

        request.upload.onload = () => progress('processing', 100)
        request.onerror = () =>
            fail(
                'Connection failed. Check your connection and retry. If processing started, check retrieval before retrying.',
            )
        request.ontimeout = () =>
            fail(
                'The server did not confirm indexing in time. Check retrieval before retrying, or try a smaller file.',
            )
        request.onabort = () =>
            fail(
                'Upload stopped before confirmation. Check retrieval before retrying.',
            )
        request.onload = () => {
            try {
                const body: unknown = JSON.parse(request.responseText)

                if (request.status !== 201) {
                    const parsed = uploadErrorSchema.safeParse(body)
                    const error = parsed.success ? parsed.data.error : undefined

                    fail(
                        error?.message ??
                            'Upload failed. Check document services and retry.',
                        error?.retryable,
                    )

                    return
                }

                resolve(uploadedSchema.parse(body))
            } catch {
                fail(
                    'The server returned an unexpected response. Check retrieval before retrying.',
                )
            }
        }

        if (signal.aborted) {
            fail('Upload stopped.')

            return
        }

        const form = new FormData()
        form.append('file', file)
        progress('uploading', 0)
        request.send(form)
    })
}
