import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

Range.prototype.getClientRects = () => ({
    length: 0,
    item: () => null,
    [Symbol.iterator]: () => [][Symbol.iterator](),
})

Range.prototype.getBoundingClientRect = () => new DOMRect()

HTMLElement.prototype.scrollIntoView = () => {}

afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
})
