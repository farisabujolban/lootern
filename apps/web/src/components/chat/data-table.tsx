import { useId, useMemo, useState } from 'react'
import {
    flexRender,
    getCoreRowModel,
    getPaginationRowModel,
    getSortedRowModel,
    useReactTable,
    type ColumnDef,
    type SortingState,
} from '@tanstack/react-table'
import type { TableAttachment } from '@/api'
import { Button } from '@/components/ui/button'
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@/components/ui/table'

type Row = TableAttachment['rows'][number]
type Cell = Row[string]

function display(value: Cell, format: string): string {
    if (value === null) return 'Unknown'
    if (format === 'boolean' && typeof value === 'boolean')
        return value ? 'Yes' : 'No'
    // No locale, timezone, rounding, or numeric-string coercion.
    return String(value)
}

function compare(left: Cell, right: Cell): number {
    if (left === right) return 0
    if (left === null) return 1
    if (right === null) return -1
    const leftType =
        typeof left === 'number' ? 0 : typeof left === 'boolean' ? 1 : 2
    const rightType =
        typeof right === 'number' ? 0 : typeof right === 'boolean' ? 1 : 2
    if (leftType !== rightType) return leftType - rightType
    if (typeof left === 'number' && typeof right === 'number')
        return left - right
    return String(left) < String(right) ? -1 : 1
}

export function DataTable({ attachment }: { attachment: TableAttachment }) {
    const descriptionId = useId()
    const [sorting, setSorting] = useState<SortingState>([])
    const columns = useMemo<ColumnDef<Row>[]>(
        () =>
            attachment.columns.map((column, index) => ({
                id: column.key,
                accessorFn: (row) => row[column.key],
                header: ({ column: control }) => (
                    <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Sort ${column.label}, column ${index + 1}`}
                        onClick={control.getToggleSortingHandler()}
                    >
                        {column.label}
                        <span aria-hidden="true">
                            {control.getIsSorted() === 'asc'
                                ? ' ↑'
                                : control.getIsSorted() === 'desc'
                                  ? ' ↓'
                                  : ' ↕'}
                        </span>
                    </Button>
                ),
                cell: ({ row }) =>
                    display(row.original[column.key], column.format ?? 'text'),
                sortingFn: (a, b) =>
                    compare(a.original[column.key], b.original[column.key]),
                sortDescFirst: false,
            })),
        [attachment.columns],
    )
    // TanStack v8 manages only the supplied data; no transport callbacks are used.
    // eslint-disable-next-line react-hooks/incompatible-library
    const table = useReactTable({
        data: attachment.rows,
        columns,
        state: { sorting },
        onSortingChange: setSorting,
        getCoreRowModel: getCoreRowModel(),
        getSortedRowModel: getSortedRowModel(),
        getPaginationRowModel: getPaginationRowModel(),
        initialState: { pagination: { pageSize: 10 } },
        enableMultiSort: false,
    })
    const pagination = table.getState().pagination
    const name = attachment.title ?? 'Query result'
    return (
        <section aria-label={name} className="min-w-0 space-y-2">
            <p id={descriptionId} className="text-sm text-muted-foreground">
                Sorting and pagination apply only to the{' '}
                {attachment.rows.length} supplied rows. No additional database
                records are fetched. Null values display as Unknown.
            </p>
            {attachment.metadata.query_truncated && (
                <p role="note" className="text-sm text-muted-foreground">
                    The query result was truncated by the server. Additional
                    rows were omitted before this table was created.
                </p>
            )}
            {/* Keyboard focus lets users scroll wide query results horizontally. */}
            <div
                role="region"
                aria-label={`${name} scroll area`}
                aria-describedby={descriptionId}
                // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                tabIndex={0}
                className="max-w-full overflow-x-auto rounded-md border focus-visible:ring-2 focus-visible:ring-ring"
            >
                <Table>
                    <caption className="p-2 text-left font-medium">
                        {name}
                    </caption>
                    <TableHeader>
                        {table.getHeaderGroups().map((group) => (
                            <TableRow key={group.id}>
                                {group.headers.map((header) => (
                                    <TableHead
                                        key={header.id}
                                        scope="col"
                                        aria-sort={
                                            header.column.getIsSorted() ===
                                            'asc'
                                                ? 'ascending'
                                                : header.column.getIsSorted() ===
                                                    'desc'
                                                  ? 'descending'
                                                  : 'none'
                                        }
                                    >
                                        {flexRender(
                                            header.column.columnDef.header,
                                            header.getContext(),
                                        )}
                                    </TableHead>
                                ))}
                            </TableRow>
                        ))}
                    </TableHeader>
                    <TableBody>
                        {table.getRowModel().rows.length ? (
                            table.getRowModel().rows.map((row) => (
                                <TableRow key={row.id}>
                                    {row.getVisibleCells().map((cell) => (
                                        <TableCell key={cell.id}>
                                            {flexRender(
                                                cell.column.columnDef.cell,
                                                cell.getContext(),
                                            )}
                                        </TableCell>
                                    ))}
                                </TableRow>
                            ))
                        ) : (
                            <TableRow>
                                <TableCell colSpan={attachment.columns.length}>
                                    No results.
                                </TableCell>
                            </TableRow>
                        )}
                    </TableBody>
                </Table>
            </div>
            <div
                className="flex flex-wrap items-center justify-end gap-2"
                role="group"
                aria-label={`${name} pagination`}
            >
                <span
                    className="text-sm text-muted-foreground"
                    aria-live="polite"
                >
                    Page {pagination.pageIndex + 1} of{' '}
                    {Math.max(1, table.getPageCount())}
                </span>
                <Button
                    variant="outline"
                    size="sm"
                    disabled={!table.getCanPreviousPage()}
                    onClick={() => table.previousPage()}
                >
                    Previous
                </Button>
                <Button
                    variant="outline"
                    size="sm"
                    disabled={!table.getCanNextPage()}
                    onClick={() => table.nextPage()}
                >
                    Next
                </Button>
            </div>
        </section>
    )
}
