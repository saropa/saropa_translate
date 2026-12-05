# Removing unused texts where resources share an English file

`keyscan remove --resource <English file>` always stopped with the unknown-resource error when two resources listed that file, a valid setup, and the Problems tab passes nothing but the file. The matching cause advised listing the file exactly once, and a resource whose files could not be listed was reported as unknown instead of with its own fault.

## Finish Report (2026-12-05)

### Scope

(A) hub Python code and tests, (B) VS Code extension.

### Changes

- `hub/cli/keyscan.py`: a reference matching several resources is previewed with `preview_shared_removal`; the message `keyscan.config.shared_source` is gone.
- `hub/keyscan/scan.py`: `apply_shared_rule` is the one implementation of the shared-file rule. Two scanned resources share a text when both define its key and either an English file defines it for both or both list one language file. A text any of them reads or may read is unused in none of them; the rule repeats until sharing resources agree. `keyscan scan`, the audit `key_scan` block, the project check, removal by name or file and the dashboard helper all read a result it has run on. `defining_files` is the one answer to which English files define a key, so a key written in two files is judged the same everywhere.
- `hub/keyscan/remove.py`: `plan_removal` is the entry point of every removal path: one merged preview, one run and one Undo, each file once. It refuses (`ResourceClash`) to rewrite a language file another resource reads in a different format, and names in `unchecked` the resources that list the texts while no key scan runs for them. The preview carries `resources` (list) beside the display string `resource`.
- `hub/health/unused.py`: the check applies the same rule and lists a shared text once.
- `daemon/hub_backend.py`: the dashboard removal builds one plan, says which resources were not checked before and after, and its refusals say what to do.
- `keyscan scan` Markdown and the C17 block (`shared_texts`, present only where resources share files) say why the list differs from the check: a text held by a sharing resource, or listed once per resource.
- Duplicate resource names among scanned resources raise `ResourceClash`; the new cause `resource_clash` names the settings change and opens the file.
- The Problems tab's removal result line names resources whose code was not checked and says to search it before deleting the English line.
- `hub/keyscan/scan.py`: `matching_resources` raises the adapter's fault (as `KeyScanError`, adapter error in the chain) when nothing matches and a resource could not list its files. Added `is_scanned` and `keys_in_file`.
- `extension/src/causes.ts`, `extension/l10n/bundle.l10n.json`, `docs/analysis/run_failure_causes.md`: the `resource_unknown` sentences cover a resource name or an English file and never advise removing an entry.
- `hub/causes.py`: a removal refused as not unused, or as not in the catalog, sends the new cause `unused_list_old` with the refused texts, in place of the unknown cause that advised pressing the button again. The card says to check the project again and offers Check Again, which rechecks the open screens.

### Behavior before and after

| Case | Before | After |
|---|---|---|
| Two resources share the English file, both leave the text unused | Refused; two identical rows in the check | Removed from both sets of language files; one row |
| One of them reads the text, or may | Listed as unused; refused as unknown resource | Not listed as unused; refused as not unused |
| One of them has key scanning off | Refused as unknown resource | Removed from the scanned resource's language files only |
| Nothing matches and a resource's files cannot be listed | `resource_unknown` | The adapter's own cause |
| A key written in two English files, read through one of them | The check credited one file, removal counted both | Both apply the same rule |
| A language file listed in two formats | Rewritten for one of them | Refused, `resource_clash` |
| A removal from an out-of-date list | Unknown cause: press the button again | `unused_list_old`: Check Again |
| ts_registry: an unused ID with the same English as a used ID (one resource, or another resource on the same bundle) | The shared bundle entry was deleted; the used text lost its translation | Entry kept, listed in `kept` with the texts that need it, 0 removed, no Undo run |
| Any format: a resource not picked (unscanned, or its text left in place) lists the same language file and defines the ID | The entry was deleted from the shared language file | Entry kept and listed in `kept` |
| Two picked IDs share one bundle entry | Removed once, counted twice | Removed once, counted once; if the first ID is refused, the second is refused too and the entry stays |

### Follow-up: shared language-file entries (data loss)

Found by reading, then reproduced: with the guard switched off, the three new preview tests fail (the bundle or shared language file loses the entry). The double count was confirmed by reading the old loop, which counted every writer call although the second call on a removed entry changes nothing.

- `hub/keyscan/remove.py`: `_keep_needed` runs on every preview (`preview_removal` over its own resource, `plan_removal` over every resource of the project). A language-file entry is deleted only when every text that reads it, in every resource listing that file, is being removed; `base.file_key` maps each text to the entry, so ts_registry's English-text keys and the ID-keyed formats follow one rule. Kept entries go to `RemovalPreview.kept` (`KeptEntry`: file, language, entry, picked IDs, the remaining texts that need it), into `as_dict()["kept"]`, the change set Markdown and `kept_lines`. `apply_removal` writes one entry once and counts it once; a refused ID protects its entry from the other IDs of the same entry.
- `hub/cli/keyscan.py`: the preview and the result print the kept lines; the removal JSON carries `kept`.
- `daemon/hub_backend.py`: the dashboard preview lines and the result text include the kept lines.
- `hub/l10n/locales/en/keyscan.json`: `keyscan.remove.kept`.
- Extension: `problemsModel.ts` `keptTranslations` reads `kept`; `problems.ts` appends one neutral sentence per kept translation to the Remove Unused result line (same line, not a second warning, style guide 7.11); new string in `l10n/bundle.l10n.json`. Warnings on the touched line: the unchecked-resource caveat (fix: search that code before deleting the English line) and the English-only notice (fix: delete the English line by hand); the kept sentence is information, no fix needed.
- Formats checked: only ts_registry writes language entries under anything other than the text ID (`FILE_KEY` meta). arb, html_tm, vscode_nls, vscode_l10n_bundle, vscode_en_json and web_json key by ID; static_json has no scanner, so it is never offered for removal. ID-keyed formats are exposed only through a shared language file, covered by the same rule.
- Tests: `test_keyscan_remove` (new `SharedEntryTests` 4, `SharedLanguageFileTests` 1), `test_keyscan_cli` (new `SharedBundleEntryCliTests` 2). Passed, one process per file, cache isolated: `test_keyscan_remove` 18, `test_keyscan_cli` 41, `test_keyscan_safety` 15, `test_click_confirm` 13, `test_l10n_config` 8, `test_l10n_t` 23, `test_l10n_hardcoded` 11, `test_strings_fragments` 7, `test_daemon_live_actions` 17. Extension after `npx tsc -p .`: `problems.controller` 92 (new 1), `problems.screen` 85, `suite` 32. `scripts/build.py check` passed.
- Limits (the first two fixed by the follow-up below): when the refused ID of a shared entry comes second, the first ID has already removed the entry (C6 has no read-only refusal check); when every translation is kept, the Problems line still opens with "No translation of {id} is left to remove", followed by the kept sentence; the scan credits an English-text lookup (`vscode.l10n.t('On')`) to the first ID with that English only, so the other ID can be listed unused while the entry is kept.

### Follow-up: review findings on one removal plan

A code review (reading only) listed nine findings plus one about refused shared entries. Each got a test that failed before its fix; all are fixed. The root fix: every removal path makes one plan for every picked text, across English files and resources.

| # | Finding | Confirmed by | Fix |
|---|---|---|---|
| 1 | Every entry kept: screen said "No translation of {id} is left to remove" | `problems.controller` new test failed | Rows split into removed, kept and English-only from `removed_keys` and `kept[].keys`; kept rows get "{id} was not removed from the language files. Delete it from the English file by hand." plus the kept sentence |
| 2 | IDs sharing English in two files of one resource never removable | CLI test: no way to name both in one run (exit 2); screen ran one removal per file | `keyscan remove --item FILE KEY` (repeatable, mixes with `--resource`); `plan_removal` merges selections per resource; the screen sends one preview and one removal for every row |
| 3 | Second resource's keys filed under the first resource's ref, refused UNKNOWN_KEY | Write test: `webOnly` refused "not in the English source" | `FileChange.owners`; `commit_value(resource_name=...)` and `_resolve(name=...)` pick the owning resource; `c6_writer` passes it |
| 4 | `_merged` dropped a same-ID entry with other English | Preview listed only "Unused text" | Merge dedupes by (ID, entry). The write path then refuses the second entry (C12 history is keyed by file, ID and language, so both entries share one history); it is listed and reported, never silent |
| 5 | Count and Undo included kept IDs | Same screen test (count 2, Undo both) | Count, hidden rows and Undo IDs come from `removed_keys` of the removal's own answer |
| 6 | Sharing resources with different English files block each other forever | `kept` named web's unused copy | `_with_sharers` adds the same ID of every scanned sharer (scan rule's sharing) that also reports it unused; an ID a sharer reads is never on an unused list, unscanned sharers still keep the entry |
| 7 | `_keep_needed` skipped unlistable resources | Removal went ahead | `listed_refs` fault stops the removal (adapter error chained, so the cause is `project_settings_invalid`) |
| 8 | File listed only by unscanned resources gave `unused_list_old` + Check Again | CLI cause was `unused_list_old` | New reason `not_scanned`, new cause `resource_not_scanned` naming the resource, with Open File (else Open Settings) |
| 9 | Caveats appended for failed or stopped removals | Screen test: failed second file still showed "web was not checked" | Caveats read only from the document of the outcome they describe: the removal's answer, or the preview when no removal ran |
| - | Refused second ID of a shared entry left it deleted | Blocked `panel.unused` after `panel.copy` deleted "Unused text" | `commit.check_clear` (the removal guards of `commit_value`, no write); `apply_removal` asks every ID of a shared entry first and refuses all on one refusal |

Files: `hub/keyscan/remove.py`, `hub/keyscan/__init__.py` (`file_selections` replaces `preview_shared_removal`), `hub/cli/keyscan.py`, `hub/write/commit.py`, `hub/causes.py`, `hub/l10n/locales/en/keyscan.json`, `extension/src/causes.ts`, `extension/src/screens/tabs/problems.ts`, `extension/src/screens/tabs/problemsModel.ts`, `extension/l10n/bundle.l10n.json` (regenerated), `docs/analysis/run_failure_causes.md`, tests below.

Warnings on the Problems removal line, each with its fix: nothing removed and only English holds the text (delete it from the English file by hand); nothing removed because translations are kept (delete it from the English file by hand; the kept sentence says which texts need the translation); unchecked resource (search its code for the text ID before deleting the English line); `resource_not_scanned` row error (turn the key scan on in the settings file, Open File). No warning without a fix.

Tests, one process per file, cache isolated: `test_keyscan_remove` 23 (new 5), `test_keyscan_cli` 43 (new 2), `test_write_commit` 32, `test_causes` 20, `test_keyscan_safety` 15, `test_click_confirm` 13, `test_keyscan_config` 7, `test_daemon_live_actions` 17. Extension after `npx tsc -p .`: `problems.controller` 95 (new 3, 2 updated for the one-run shape), `causes` 22 (new 1), `problems.screen` 85, `problems.held` 34, `problems.projconf` 16, `problems.plurals` 6, `problems.kind` 6, `problems.reasons` 4, `problems.overlap` 2, `problems.fixtures` 1, `strings.keys` 1, `suite` 32, `contract` 13. `scripts/build.py check` passed; `node tools/l10n.js --check` up to date.

Limits: two entries with one ID in one language file (ts_registry, different English per resource) share one level history, so only the first is removed and the second is reported refused; the French and Arabic catalogs lack the new strings (they fall back to English until the hub translates them).

### Follow-up: second review of the one-plan removal

A second code review (reading only) listed six findings. Python findings were reproduced with tests that failed before the fix; the extension findings were reproduced by switching the compiled fix back to the old behavior (the new tests then fail).

| # | Finding | Fix |
|---|---|---|
| 1 | One refused value exited 1; the screen discarded the JSON, turned every row red, offered no Undo | The JSON carries `refused_items` (with reason `codes`); a failed run whose answer says `written: true` is read: only refused rows turn red with their fix (locked: unlock on Review; other: delete the entry by hand), removed rows are counted with Undo; a write where every written text was also refused still gets a line and its Undo |
| 2 | `removed_keys` and `kept[].keys` are bare IDs; rows matched by ID | `removed_items`, `kept_items`, `refused_items` name each item as the caller passed it (English file or resource, ID); `FileChange` pairs and `KeptEntry.owners` carry the owning resource; `_merged` keeps one pair per owner |
| 3 | One `--item` triple per text on one command line (Windows limit near 500 texts) | `keyscan remove --items FILE` (`-` for stdin): a JSON list of `{resource, key}`; the screen sends the list on stdin, one plan, no batching |
| 4 | `written: false` (changes not allowed) exited OK and the screen said removed | That answer names no removed text (`removed_keys: []`, `removed_items: []`, `not_written`); the screen keeps the rows and says nothing was written with Allow Changes on the line (or the Setup > Languages switch; read-only projects get the neutral line) |
| 5 | An ID in two English files with different English: only the first file's entry was planned | `_preview` keeps every distinct entry with its English file; `commit_value` and `check_clear` take `source_path` so each entry is reached. The second entry shares the first's C12 level history, so the write path refuses it (`level_refused`); it is reported and its row says to delete the entry by hand |
| 6 | A key starting with `-` broke `--item` | Covered by `--items` (keys are data) |

Also: an answer without `written` (no document) no longer counts every picked text as removed; the rows stay and the line says to Refresh. A run-end check that put values back hides no row and keeps the Undo.

Tests, one process per file, cache isolated: `test_keyscan_remove` 24 (new 1), `test_keyscan_cli` 49 (new 6), `test_keyscan_safety` 15, `test_write_commit` 32, `test_audit_c5` 17, `test_daemon_live_actions` 17, `test_l10n_t` 23, `test_l10n_hardcoded` 11. Extension after `npx tsc -p .`: `problems.controller` 100 (new 5, 5 updated), `problems.screen` 85, `problems.held` 34, `problems.plurals` 6, `screens.host` 50, `strings.keys` 1, `causes` 22. `node tools/l10n.js --check` up to date; `scripts/build.py check` passed.

Limits: the second entry of an ID with two English files is refused, not removed (C12 history per file, ID and language); a removal stopped part-way, or one that fails with an exception after writing, still ends its rows with no line and no Undo; a write whose file-run record fails (`BackupError`) has no one-click Undo; the French and Arabic catalogs lack the new strings.

### Test audit

Test folders were searched for the changed symbols and strings. No existing assertion breaks.

### Tests

One process per file, cache isolated. Passed: `test_keyscan_cli` 39, `test_daemon_live_actions` 17, `test_daemon_server` 29, `test_entry_dispatch` 53 (1 skipped), `test_keyscan_remove` 13, `test_keyscan_safety` 15, `test_keyscan_config` 7, `test_keyscan_formats` 23, `test_keyscan_lex` 12, `test_keyscan_python` 8, `test_health` 58, `test_health_speed` 17, `test_causes` 20, `test_click_confirm` 13, `test_l10n_config` 8, `test_l10n_hardcoded` 11, `test_audit_run` 18, `test_report_views` 28, `test_report_pages` 21, `test_problems_export` 17, `test_key_lines` 11, `test_lookup` 21, `test_plural_literal_keyword` 15, `test_validate_garble` 30, `test_manifest_create` 23. Extension after `npx tsc -p .`: `causes` 21, `contract` 13, `inline.anchors` 10, `overview.controller` 67, `problems.controller` 91, `problems.fixtures` 1, `problems.held` 34, `problems.overlap` 2, `problems.plurals` 6, `problems.projconf` 16, `problems.reasons` 4, `problems.screen` 85, `runService.oneModel` 10, `suite` 32, `textDiff` 25. `scripts/build.py check` passed.

### Known limits

- `keyscan scan --format csv`, the report pages and the dashboard key scan page list entries per resource and do not show `shared_texts`.
- A resource whose key scan is off is never proof either way: it is named, and the English line is deleted by hand.
- A red row shows the cause's two sentences without the button; the button is on the run bar.

### Tracking

CHANGELOG updated. README and PROVENANCE need no change. No bug file closed.

Open: `bugs/infra_keyscan_removal_unreported_writes_without_undo.md` (removals without a result line or Undo, the unreviewed dashboard path, the unreviewed last round of changes).
