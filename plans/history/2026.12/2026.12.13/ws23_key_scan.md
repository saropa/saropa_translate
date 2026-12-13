# WS23: Two-way key scan per project

> **Archived 2026-12-13.** Tasks 1-4 done. Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: tasks 1-4 built (CLOUD); task 5 LOCAL open. Wave 3 (after WS05 read side). Mode: CLOUD with fixture source trees; LOCAL for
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

## Open items found

1. Command name: the plan says `keys scan`, but WS20 already ships `keys` for API keys. The command is
   `translate.py keyscan scan|remove` (`hub/cli/keyscan.py`, discovered by the WS07 dispatcher), with
   one row added to `scripts/translate.py`, `scripts/README.md` and the WS01 entry test's expected set.
2. Project config: the scan reads the WS07 config (`hub.project_config`). Each resource takes an
   optional `key_scan` section, passed through as an adapter key: `sources`, `exclude`, `accessors`,
   `functions`, `english_functions`, `dynamic_keys`, `enabled`, and for `html_tm` `hash`
   (`algorithm`, `length`, `normalize`) and `attributes`.
3. C17 additions (this workstream owns C17): every item carries `resource` (the WS07 resource name);
   `skipped_resources` lists catalogs not scanned (`no_scanner` for `static_json`, `disabled`). The
   audit (WS07) includes `key_scan` since 2026-11-29 (`hub/cli/audit.py` `key_scan_block`, added for
   the WS08 live dashboard); a scan that cannot read a file leaves the block out and the project shows
   as not scanned.
4. Removal routing: this repository and registered projects with `migration_approved` remove each
   locale value through C6 (`hub.keyscan.c6_writer` over `commit_value`, one run, `end_run` re-verify,
   run backup); every other project gets a printed change set. C6 never writes the English source, so
   the English keys are listed for a hand edit after the removal. Decided 2026-11-29 (no owner question):
   no English-source removal for now. It would change C6, which WS09 owns and which refuses English
   files on purpose, and the scan is unverified on real projects (task 5). A wrong "unused" on an English
   file breaks the app: a Flutter build loses a getter, and a JSON lookup shows the raw key. Revisit
   after task 5 shows the scan matches the real projects. Writing the change set into a D35 bug file
   is left to the bug report code (8.7).
5. saropa.com hash (the open item above): the scanner needs the hash stated in config and refuses to
   guess. It hashes each HTML text node and listed attribute; whether the site extractor uses the same
   units (it may take whole blocks with inline markup) is unverified and is what task 5 checks.
6. Unverified from the cloud, for task 5: the real accessor names in the Flutter projects, what
   `// l10n:passthrough` covers in saropa_lints, the drift web lookup function name, and the log-capture
   registry function names (`t`, `vt` are the defaults for `ts_registry` only).
7. Lexer limits: a TS regex literal in an unusual position can be read as division; the file then stops
   the scan with an error naming it, never a partial result.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: tasks 1-4 done (cloud), branch `claude/project-thread-6inwhx` (the session's branch, not
  `ws23-key-scan`), PR #16. `scripts/.shared/hub/keyscan/` (C17 types, driver, six scanner modules, lexer,
  removal), `hub/cli/keyscan.py`, catalog area `keyscan`, fixtures `fixtures/keyscan/` (seven synthetic
  projects, one per adapter with a scanner). Tests: `test_keyscan_formats.py` 23, `test_keyscan_config.py`
  7, `test_keyscan_lex.py` 12, `test_keyscan_remove.py` 11, `test_keyscan_cli.py` 15 (68 new).
  After merging main (WS07 CLI): `python3 -B scripts/build.py full tooling bench hub models` passed,
  tooling 48, bench 37, hub 683, models 24 (792 tests). Python 3.13.18 (Linux). Unverified: every real project (task 5, LOCAL); Windows paths in the CLI
  (LOCAL-VERIFY).
- 2026-11-29: removal wired to the WS09 write path (merged in PR #17). Locale values go through
  `commit_value` with owner provenance and a C12 reason; refused values (blocked, protected) are reported
  and the others continue; English sources are listed for a hand edit. Tests: `test_keyscan_remove.py`
  13 (one runs the real `commit_value` on a temp copy), `test_keyscan_cli.py` 16.
- 2026-11-30: checked against the code on `build/plans` (suites not re-run). Tasks 1-4 are present. Task
  5 stays open: no recorded run on real projects (`bugs/human/WS23_KEY_SCAN_ON_REAL_PROJECTS.md`).
  Removing an unused text from the extension waits on the unmerged `build/w3-1` (owner ruling O1; the
  command still wants a typed "yes"). Writing a change set into a D35 bug file (open item 4) is not
  built.
- 2026-11-30: `build/w3-1` is on `main` (7f30b12): `keyscan remove` accepts the confirm click. This
  supersedes the extension wait in the entry above. Not checked in a real VS Code window.
