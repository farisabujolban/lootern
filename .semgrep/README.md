# Pinned Semgrep rules

The wrapper pins Semgrep CE 1.140.0 and validates the JSON report, selected
file coverage, and checksums in [manifest.json](manifest.json). Setup and
commands belong in the root [README](../README.md#optional-source-scan).

These five rules are unmodified copies from
[semgrep/semgrep-rules at c926e0d](https://github.com/semgrep/semgrep-rules/tree/c926e0d811e0a67cda65e0486d3c265d6ff500e1),
a fixed upstream revision. This small initial inventory was selected
for local Python and browser/React checks, then tested with the pinned engine.
It is not a current registry ruleset or comprehensive security coverage.

| Original rule ID | Language | Selected check |
| --- | --- | --- |
| `eval-detected` in `python/lang/security/audit` | Python | Dynamic evaluation. |
| `subprocess-shell-true` | Python | Dynamic subprocess commands with `shell=True`. |
| `eval-detected` in `javascript/browser/security` | TypeScript | Dynamic evaluation. |
| `insecure-innerhtml` | TypeScript | Nonliteral DOM `innerHTML` assignment. |
| `react-dangerouslysetinnerhtml` | TSX | Function-parameter taint reaching React HTML injection. |

Semgrep prefixes IDs with `rules` and their upstream directory to distinguish
the two original `eval-detected` IDs. Original IDs, metadata, and license notices
remain intact. The JavaScript rules also declare JavaScript, but this wrapper
selects only `.py`, `.ts`, and `.tsx` files.

The upstream [LICENSE](LICENSE) grants LGPL 2.1 rights with the Commons Clause
v1.0 condition. These are source-available rules, not unrestricted open-source
rules. They permit this local scan use; the Commons Clause restricts selling
products or services substantially derived from their functionality. Preserve
this notice and the upstream license when redistributing. The base license is
[GNU LGPL 2.1](COPYING.LESSER).
No subscription or hosted analysis is used.

Fixtures end in `.txt` so deliberate vulnerabilities are data for explicit
verification rather than maintained application source. `pnpm security:scan:verify`
copies them to real source extensions, checks each rule ID, and exercises clean
Python/TypeScript/TSX, maintained test/script/migration/config paths, parse errors,
and malformed rules with the real engine. CLI-substitute tests cover missing
tools, version mismatches, all severities, timeouts, partial output, and hook
failure propagation.

These pattern and local taint rules cannot establish security across functions
or files. React taint coverage depends on supported parameter syntax; the fixture
uses a typed props parameter. A clean result does not establish absence of
vulnerabilities. There are no rule exclusions or source suppressions in this
initial integration. Update upstream files, provenance and checksums together,
review license terms, and run positive/negative fixtures before changing rules
or the engine version.
