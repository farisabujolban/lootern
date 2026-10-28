import { defineConfig, mergeConfig } from 'vite'
import { fileURLToPath } from 'node:url'
import appConfig from '../../vite.config.ts'

export default mergeConfig(
    appConfig,
    defineConfig({
        base: '/__fixture/editor/',
        build: {
            outDir: 'test-editor-dist',
            emptyOutDir: true,
            rolldownOptions: {
                input: fileURLToPath(
                    new URL('./editor-harness.html', import.meta.url),
                ),
            },
        },
    }),
)
