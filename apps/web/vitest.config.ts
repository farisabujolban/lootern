import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config.ts'

export default mergeConfig(
    viteConfig,
    defineConfig({
        test: {
            environment: 'jsdom',
            include: ['tests/**/*.test.{ts,tsx}'],
            setupFiles: ['tests/setup.ts'],
            coverage: {
                provider: 'v8',
                include: ['src/**/*.{ts,tsx}'],
                exclude: ['src/generated/**', 'src/**/*.d.ts'],
                reportsDirectory: 'coverage',
                reporter: ['text', 'html', 'lcov', 'json-summary'],
            },
        },
    }),
)
