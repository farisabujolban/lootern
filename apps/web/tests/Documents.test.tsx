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
