import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import type { Plugin } from 'vite'
import { fileURLToPath, URL } from 'node:url'
import { readFileSync } from 'node:fs'

function resetChatFlag(): Plugin {
    let enabled = false

    return {
        name: 'lootern-reset-chat-flag',
        configResolved(config) {
            enabled = config.env.VITE_LOOTERN_SHOW_RESET_CHAT_BUTTON === 'true'
        },
        transformIndexHtml() {
            return [
                {
                    tag: 'meta',
                    attrs: {
                        name: 'lootern-show-reset-chat-button',
                        content: String(enabled),
                    },
                    injectTo: 'head',
                },
            ]
        },
    }
}

export default defineConfig({
    envDir: fileURLToPath(new URL('../../', import.meta.url)),
    plugins: [
        resetChatFlag(),
        react(),
        tailwindcss(),
        {
            name: 'editor-dependency-notices',
            generateBundle() {
                this.emitFile({
                    type: 'asset',
                    fileName: 'assets/editor-dependencies.txt',
                    source: readFileSync(
                        new URL(
                            '../../docs/notices/editor-dependencies.txt',
                            import.meta.url,
                        ),
                        'utf8',
                    ),
                })
            },
        },
    ],
    build: { sourcemap: true },
    worker: {
        format: 'es',
        rolldownOptions: {
            output: {
                entryFileNames: 'assets/grammar/[name]-[hash].js',
                chunkFileNames: 'assets/grammar/chunks/[name]-[hash].js',
                assetFileNames: 'assets/grammar/[name]-[hash][extname]',
            },
        },
    },
    resolve: {
        alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
        host: '127.0.0.1',
        port: 5173,
        strictPort: true,
        proxy: {
            // Preserve the browser-facing Host for the API's upload origin check.
            '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
        },
    },
})
