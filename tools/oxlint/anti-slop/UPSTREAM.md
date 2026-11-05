# Vendored anti-slop

Source: https://github.com/dmmulroy/anti-slop
Commit: `13909c9e07590f5a85d93c62712259fe14a883f7`

Copied `skills/install-anti-slop/assets/anti-slop/` unchanged into
`tools/oxlint/anti-slop/` using the upstream install script. The root upstream
MIT license is included as `LICENSE`. Nested Stylistic license and provenance
remain under `vendor/eslint-stylistic/`.

All 18 generic rules and native `oxc/no-accumulating-spread` are enabled at
error severity. Effect rules are shipped but not enabled because this workspace
has no direct Effect dependency. No rule implementations were customized.
Oxlint and `@oxlint/plugins` are pinned together at 1.90.0. ESLint remains
responsible for its existing checks. React Doctor retains its own dependency
resolution; no Oxlint override is applied.
