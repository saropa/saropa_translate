# Dependency alert check

Snapshot, 2026-11-29.

## Finding

- Package: `minimatch`, medium, GHSA-g3hv-75wg-m249 (denial of service through glob pattern amplification). It was the only open alert.
- Reached through `@vscode/vsce`, the packaging tool in `extension/`. `npm audit` reported 2 moderate entries (`minimatch`, `@vscode/vsce`).
- Not shipped in the `.vsix`: both are development dependencies and `.vscodeignore` excludes `node_modules`.
- First patched version 11.0.1. `npm audit` suggested an older `@vscode/vsce`, a major-version downgrade; it was not taken.

## Outcome

- 9d98dcf added the override `"minimatch@^10": "^11.0.1"` (11.0.9 installed). `npm audit` then reported 0 vulnerabilities, 129 of 129 extension tests passed and the package built.
- GitHub alert 1 reads `fixed` (checked 2026-11-29, local time).

## Unverified

- Behavior of the packaging tool with `minimatch` 11 beyond one successful package build.
