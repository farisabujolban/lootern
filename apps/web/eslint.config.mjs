import js from '@eslint/js'
import { defineConfig, globalIgnores } from 'eslint/config'
import tailwind from 'eslint-plugin-better-tailwindcss'
import jsxA11y from 'eslint-plugin-jsx-a11y'
import reactHooks from 'eslint-plugin-react-hooks'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default defineConfig([
    globalIgnores([
        'dist/**',
        'coverage/**',
        'src/generated/**',
        'playwright-report/**',
        'test-results/**',
        'test-editor-dist/**',
    ]),
    {
        files: ['**/*.{js,mjs,cjs,ts,tsx}'],
        extends: [js.configs.recommended],
    },
    {
        files: ['**/*.{ts,tsx}'],
        extends: [tseslint.configs.recommendedTypeChecked],
        languageOptions: {
            parserOptions: {
                projectService: true,
                tsconfigRootDir: import.meta.dirname,
            },
        },
    },
    {
        files: ['src/**/*.{ts,tsx}', 'tests/**/*.{ts,tsx}'],
        extends: [
            reactHooks.configs.flat.recommended,
            jsxA11y.flatConfigs.recommended,
        ],
        languageOptions: { globals: globals.browser },
        plugins: { 'better-tailwindcss': tailwind },
        settings: {
            'jsx-a11y': {
                components: { Button: 'button', Textarea: 'textarea' },
            },
            'better-tailwindcss': {
                cwd: import.meta.dirname,
                entryPoint: './src/index.css',
                rootFontSize: 16,
            },
        },
        rules: {
            ...tailwind.configs.correctness.rules,
            'better-tailwindcss/enforce-canonical-classes': 'error',
            'better-tailwindcss/no-duplicate-classes': 'error',
            'better-tailwindcss/no-deprecated-classes': 'error',
        },
    },
    {
        files: [
            '*.{js,mjs,cjs,ts}',
            'scripts/**/*.{js,mjs,cjs}',
            'tests/**/*.{js,mjs,cjs}',
        ],
        languageOptions: { globals: globals.node },
    },
])
