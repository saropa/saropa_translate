# WS23: Two-way key scan per project

Status: not started. Wave 3 (after WS05 read side). Mode: CLOUD with fixture source trees; LOCAL for
runs on real projects. Branch: `ws23-key-scan`. Owner ruling R31.

## Goal

For each project, report (a) keys or strings used in the project's source files that are missing from
its translation catalogs, and (b) keys in the catalogs that the project does not use. Read-only: any
removal is an explicit user action under the approval rules.

## Rulings that bind it

- R31 (above). Dynamically built keys are reported as **undetermined**, never auto-deleted.
- Removal of an unused key is an explicit user action: in this repository through the write path (C6);
  in another project only after its migration is approved, otherwise as a change set in a D35 bug.
- The scanner reads project files only; it never runs project code, builds or tests (same as WS06).

## Scanner approach per format (proposal per format; patterns live in one module per format)

| Project format | Source files | Key use found by | Catalog side (C4 adapter) |
|---|---|---|---|
| Flutter ARB (contacts, jupiter-tablet, kykto, radiance) | `lib/**/*.dart` | getter access on the generated localizations class (`AppLocalizations.of(context).<key>`, `l10n.<key>`, `context.l10n.<key>` and the project's own accessor names from config) | `arb` |
| VS Code `en.json` (saropa_lints, saropa_workspace) | `src/**/*.ts` | literal first argument of `l10n('<key>')` (the lints `check_l10n_keys.py` pattern) and `// l10n:passthrough` markers | `vscode_en_json` |
| VS Code `package.nls` (all extensions) | `package.json` | `%key%` references | `vscode_nls` |
| `vscode.l10n` bundles (log-capture, drift advisor) | `src/**/*.ts` | literal argument of `vscode.l10n.t('<English>')` and the project's registry functions (`t()`, `vt()`); the English text is the key | `vscode_l10n_bundle`, `ts_registry` |
| Web JSON (drift advisor web) | `assets/web/**/*.ts`, `*.js` | literal argument of the web lookup function named in config | `web_json` |
| saropa.com TM | page and article sources through the project's extractor rules | content-hash keys recomputed from extracted English (read-only re-implementation of the hash, checked against the TM) | `html_tm` |

Dynamic keys: a call whose argument is not a single string literal (template literal with
substitutions, concatenation, variable, computed member access) is listed as **undetermined** with
file and line. A catalog key that matches the literal prefix of an undetermined call (for example
`'status.' + name` against `status.idle`) is reported as **possibly used**, not unused. Per-project
config may list extra accessor names and known dynamic families (`dynamic_keys: ["voiceLex*"]`), which
move matches from undetermined to used.

## Owns

- `scripts/.shared/hub/keyscan/` (new: `scan.py`, one module per source format)
- `scripts/.shared/hub/cli/keyscan.py` (`keys scan <project> [--format md|csv|json]`)
- `scripts/.shared/hub/tests/test_keyscan_*.py`, `fixtures/keyscan/` (tiny fake source trees)
- `changelog.d/ws23.md`

## Interface (contract C17, joins the audit JSON C5 under `key_scan`)

```json
{"key_scan": {"missing_from_catalog": [{"key": "...", "file": "lib/a.dart", "line": 12}],
              "unused_in_source": [{"key": "...", "resource": "..."}],
              "possibly_used": [{"key": "...", "pattern": "status.*", "file": "...", "line": 3}],
              "undetermined_calls": [{"file": "...", "line": 40, "expression": "..."}],
              "scanned_files": 0, "scanner_version": "..."}}
```

Shown in: the CLI (`keys scan`, and in `audit` output), the static reports (WS08), and the VS Code
screens (WS13), with filters by project and kind. "Remove unused key" appears only as an explicit
action per key or selection, with a preview, routed through the approval rules above.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | C17 types and the scan driver over C4 catalogs | CLOUD | Fixture project with one key of each kind |
| 2 | Scanners for each format above, literal and dynamic cases | CLOUD | Per format: used, missing, unused, possibly used, undetermined |
| 3 | Config extras: accessor names, `dynamic_keys` families | CLOUD | Fixture moves a family from undetermined to used |
| 4 | Remove-unused action with preview, through C6 here or a change set elsewhere | CLOUD | Non-approved project yields a change set, never a write |
| 5 | Run on every project; compare with the config audit's key findings (lints 9 missing keys in 13 locales, log-capture orphans, jupiter 51 missing keys) | LOCAL | Differences explained |

## Dependencies and parallelism

Needs WS05 (catalog side) and WS07 (C5). Independent of WS02-WS04.

## Open items

Design only: whether the saropa.com hash re-implementation is reliable enough, or the scan must call
that project's extractor (which would run its code and is not allowed without approval).

## Status log

(Contributor appends dated lines here.)
