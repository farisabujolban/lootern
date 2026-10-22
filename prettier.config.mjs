import web from './apps/web/prettier.config.mjs'

// Root browser tooling contains no Tailwind classes to sort.
export default { semi: web.semi, singleQuote: web.singleQuote }
