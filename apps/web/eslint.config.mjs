import parser from '@typescript-eslint/parser'
import tailwind from 'eslint-plugin-better-tailwindcss'

export default [
    {
        files: ['src/**/*.{ts,tsx}'],
        languageOptions: {
            parser,
            parserOptions: { ecmaFeatures: { jsx: true } },
        },
        plugins: { 'better-tailwindcss': tailwind },
        settings: {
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
]
