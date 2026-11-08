import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Documents from '../src/Documents'
import type { uploadDocument } from '../src/document-upload'

const upload = vi.fn<typeof uploadDocument>()

beforeEach(() => {
    upload.mockReset()
})

describe('document uploads', () => {
    it('shows selected files, processing, and success only after indexing', async () => {
        let complete!: (
            value: Awaited<ReturnType<typeof uploadDocument>>,
        ) => void

        upload.mockImplementation((_file, progress) => {
            progress('uploading', 50)
            progress('processing', 100)

            return new Promise((resolve) => {
                complete = resolve
            })
        })
        render(<Documents uploadFile={upload} />)
        await userEvent.upload(
            screen.getByLabelText('Select documents'),
            new File(['text'], 'guide.txt'),
        )
        expect(screen.getByText('guide.txt')).toBeInTheDocument()
        await userEvent.click(
            screen.getByRole('button', { name: 'Upload selected files' }),
        )
        expect(screen.getByText(/Waiting for indexing/)).toBeInTheDocument()
        expect(
            screen.queryByText(/Indexed successfully/),
        ).not.toBeInTheDocument()
        await act(async () => {
            complete({
                document_id: 'a'.repeat(64),
                pages: 1,
                chunks: 2,
                status: 'indexed',
            })
            await Promise.resolve()
        })
        expect(screen.getByText(/Indexed successfully/)).toBeInTheDocument()
        expect(
            screen.getByRole('button', { name: 'Upload selected files' }),
        ).toBeDisabled()
        expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    })

    it('uploads serially, retains successes, and retries failures', async () => {
        let finish!: (value: Awaited<ReturnType<typeof uploadDocument>>) => void
        upload
            .mockImplementationOnce(
                () =>
                    new Promise((resolve) => {
                        finish = resolve
                    }),
            )
            .mockRejectedValueOnce(
                new Error(
                    'ClamAV is unavailable. Ask an operator to check the scanner, then retry.',
                ),
            )
            .mockResolvedValue({
                document_id: 'b'.repeat(64),
                pages: 1,
                chunks: 1,
                status: 'indexed',
            })
        render(<Documents uploadFile={upload} />)
        await userEvent.upload(screen.getByLabelText('Select documents'), [
            new File(['a'], 'a.txt'),
            new File(['b'], 'b.md'),
        ])
        await userEvent.click(
            screen.getByRole('button', { name: 'Upload selected files' }),
        )
        expect(upload).toHaveBeenCalledTimes(1)
        await act(async () => {
            finish({
                document_id: 'a'.repeat(64),
                pages: 1,
                chunks: 1,
                status: 'indexed',
            })
            await Promise.resolve()
        })
        await waitFor(() =>
            expect(
                screen.getByText(/ClamAV is unavailable/),
            ).toBeInTheDocument(),
        )
        await userEvent.click(
            screen.getByRole('button', { name: 'Upload selected files' }),
        )
        await waitFor(() =>
            expect(screen.getAllByText(/Indexed successfully/)).toHaveLength(2),
        )
        expect(upload).toHaveBeenCalledTimes(3)
        expect(upload.mock.calls[2][0].name).toBe('b.md')
    })

    it('retries only the file the API marked as retryable', async ({
        onTestFinished,
    }) => {
        const rejectedMessage = 'ClamAV did not report the file as clean.'
        const unavailableMessage = 'ClamAV is unavailable.'
        const attempts: string[] = []

        const send = vi
            .spyOn(XMLHttpRequest.prototype, 'send')
            .mockImplementation(function (this: XMLHttpRequest, body) {
                const file = body instanceof FormData ? body.get('file') : null

                if (!(file instanceof File)) throw new Error('Expected a file')

                const firstAttempt = !attempts.includes(file.name)
                attempts.push(file.name)
                const rejected = file.name === 'rejected.txt'
                const status = rejected ? 422 : firstAttempt ? 503 : 201

                const response =
                    status === 201
                        ? {
                              document_id: 'a'.repeat(64),
                              status: 'indexed',
                              pages: 1,
                              chunks: 1,
                          }
                        : {
                              request_id: 'upload-test',
                              error: {
                                  code: rejected
                                      ? 'document_scan_rejected'
                                      : 'document_scanner_unavailable',
                                  message: rejected
                                      ? rejectedMessage
                                      : unavailableMessage,
                                  retryable: !rejected,
                              },
                          }

                Object.defineProperties(this, {
                    status: { value: status },
                    responseText: { value: JSON.stringify(response) },
                })
                this.dispatchEvent(new Event('load'))
                this.dispatchEvent(new Event('loadend'))
            })

        onTestFinished(() => {
            send.mockRestore()
        })

        render(<Documents />)
        await userEvent.upload(screen.getByLabelText('Select documents'), [
            new File(['rejected'], 'rejected.txt'),
            new File(['guide'], 'guide.md'),
        ])

        const uploadButton = screen.getByRole('button', {
            name: 'Upload selected files',
        })

        await userEvent.click(uploadButton)
        expect(
            screen.getByText(rejectedMessage, { exact: false }),
        ).toBeVisible()
        expect(
            screen.getByText(unavailableMessage, { exact: false }),
        ).toBeVisible()
        expect(attempts).toEqual(['rejected.txt', 'guide.md'])

        await userEvent.click(uploadButton)

        expect(attempts).toEqual(['rejected.txt', 'guide.md', 'guide.md'])
        expect(screen.getByText(/Indexed successfully/)).toBeVisible()
        expect(
            screen.getByText(rejectedMessage, { exact: false }),
        ).toBeVisible()
        expect(uploadButton).toBeDisabled()
    })

    it('rejects unsupported, empty, oversized files and allows removal', async () => {
        render(<Documents uploadFile={upload} />)
        const huge = new File(['x'], 'large.pdf')
        Object.defineProperty(huge, 'size', { value: 26 * 1024 * 1024 })
        fireEvent.change(screen.getByLabelText('Select documents'), {
            target: {
                files: [
                    new File(['zip'], 'bad.docx'),
                    new File([], 'empty.txt'),
                    huge,
                ],
            },
        })
        expect(screen.getByText(/Choose PDF/)).toBeInTheDocument()
        expect(screen.getAllByText(/Choose a nonempty/)).toHaveLength(2)
        expect(
            screen.getByRole('button', { name: 'Upload selected files' }),
        ).toBeDisabled()
        await userEvent.click(
            screen.getByRole('button', { name: 'Remove bad.docx' }),
        )
        expect(screen.queryByText('bad.docx')).not.toBeInTheDocument()
        expect(upload).not.toHaveBeenCalled()
    })
})
