# Dependency notices

pglast 7.21 declares `GPL-3.0-or-later` in its installed package metadata.
The [upstream source archive](https://files.pythonhosted.org/packages/5c/81/e98770d1505aeaba2f054d2a60fba27c184815a63c2869ef469aaba74db9/pglast-7.21.tar.gz)
has SHA-256 `3354b2071095aac08ec96d63d168b53a16281c873064ab49ab55eed0d8bfd3b6`.
Upstream identifies Lele Gaifax as its author. The copied
[GNU GPL version 3](pglast-GPL-3.0.txt) is the license text for that declaration;
the declaration also permits later versions.

The bundled libpg_query has its own [BSD notice](libpg-query-LICENSE.txt), copied
unchanged from that source archive. Its vendored PostgreSQL source carries the
[PostgreSQL notice](postgresql-COPYRIGHT.txt), copied unchanged from the PostgreSQL 17 upstream COPYRIGHT file.
These notices enter the local runtime image at `/usr/share/licenses/lootern`.
The installed pglast metadata remains in the Python environment.

Before external image distribution, resolve compatible application licensing and
provide the corresponding source and notices required for the combined delivery.
Local verification does not establish external distribution readiness. This
notice does not assign a license to Lootern's own source. The
[tool design](../design/chat-application.md#implemented-sql-policy-v1) owns the
runtime policy and release boundary.

## Browser editor and grammar engine

[editor-dependencies.txt](editor-dependencies.txt) preserves the installed
CodeMirror/Lezer, Harper, and supporting dependency license files with exact
versions. Harper 3.0.0 declares Apache-2.0. Its inspected npm archive contains
both full/slim WASM files and LICENSE, with no separate NOTICE or dictionary
license file. The full WASM used here includes Harper's grammar engine and
curated English dictionary. CodeMirror and its editor dependencies carry MIT
notices. No community integration code was copied.

The selected Harper archive is
[harper.js-3.0.0.tgz](https://registry.npmjs.org/harper.js/-/harper.js-3.0.0.tgz),
SHA-1 `4dadc24344528c38130cbde4cc65ab39f2b9240f`, matching registry metadata.
The pnpm lockfile records its integrity hash. Archive contents, declarations,
and local binary behavior were checked rather than assuming development-branch
APIs. The notice file also includes optional parser dependencies and the
JavaScript package used by the separate browser fixture.

Vite includes the notices in every browser build at
`/assets/editor-dependencies.txt`. The existing Docker notice copy includes them
at `/usr/share/licenses/lootern/editor-dependencies.txt`. Image checks require
the browser notice, worker entry, and WASM binary as well as the runtime notice.

## Chat icons

The chat controls use 20 px [Google Material Symbols Outlined](https://github.com/google/material-design-icons/tree/master/symbols/web) artwork.
The [MaterialSymbol component](../../apps/web/src/components/ui/material-symbol.tsx) preserves the upstream paths and adapts the SVG wrappers to use the interface colors and sizes.
The browser build includes the [Apache License 2.0](../../apps/web/public/assets/material-symbols-LICENSE.txt)
at `/assets/material-symbols-LICENSE.txt`.

## Chat model selector

The chat model selector adapts Viora UI’s [Adaptive Slider](https://www.vioraui.dedyn.io/components/adaptive-slider)
by Kartik Mhatre for Lootern’s Gemini thinking levels. The browser build
includes the [upstream MIT license](../../apps/web/public/assets/viora-adaptive-slider-LICENSE.txt)
at `/assets/viora-adaptive-slider-LICENSE.txt`.
