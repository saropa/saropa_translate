# BUG: Problems tab cannot hand its list to an AI, and "Fix" does not say what it does

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-04
Area: Tooling (VS Code extension, Audit > Problems; `repair` command)
File: `extension/src/screens/tabs/problems.ts` (line ~73), `dashboard/js/screens/tabs/problems.js` (line ~832), `scripts/.shared/hub/cli/repair.py` (line ~97)
Locales: all (measured on `jupiter-tablet`: `de`, `es`, `fr`, `it`, `ja`, `ko`, `pt`, `zh`)
Severity: High

Owner's words: "there are known issues with my translations. i want to give it to an AI. where it the report. What does "fix" do - is it Re-translate?"

---

## Summary

Audit > Problems lists hundreds of translation problems but has no way to hand that list to an AI. No other screen or single command produces it either. Nothing near the **Fix** button says that Fix is a fixed-rule text edit with no model, not a new translation.

A second finding raises the severity. The wording and counts the owner quoted match installed extension 0.4.2, whose **Fix 100 Broken Texts** writes a doubled plural form into 94 of those 100 texts.

---

## Urgent: do not press Fix 100 Broken Texts in a window running 0.4.2

| Fact | Evidence |
|---|---|
| The quoted strings ("Broken texts need fixing", "Fix {count} Broken Text", "have no safe fix. Edit them below.") are in 0.4.2 only | `%USERPROFILE%\.vscode\extensions\saropa.saropa-translate-0.4.2\tool\dashboard\strings\problems.en.json` lines 131-136. HEAD and installed 0.4.3 say "Some texts are translated wrongly" and "Fix {count} Wrong Translation(s)" (`dashboard/strings/problems.en.json` lines 26-27, 159-164) |
| 0.4.2's repair rules reproduce the quoted counts exactly | Read-only `scan` and `plan` with 0.4.2's modules: 110 broken rows (105 plural, 4 formatting, 1 placeholder), 100 repairs, 10 skipped (all `repair.skip.no_safe_fix`) |
| 94 of the 100 repairs (47 `fr`, 47 `pt`) keep `=1` and add `one`, copied from `other` | Same run. Example below |
| HEAD and 0.4.3 treat that shape as broken and do not write it | `CHANGELOG.md`, section 0.4.3; `scripts/.shared/hub/repair/fixes.py` lines 508-533 and 562 ("adding the keyword twin of an `=N` form would override that form") |
| The bulk fix had not been written at 9:07 AM on 2026-12-04 | `%LOCALAPPDATA%\saropa-translate\backups\jupiter-tablet\` holds no `repair-*` run folder |

```
key      feedsCount (fr)
before   {count, plural, =1{1 flux} other{{count} flux}}
0.4.2    {count, plural, =1{1 flux} one{{count} flux} other{{count} flux}}

key      eraseHoldButton (fr)
before   Tout effacer (maintenez {seconds, plural, =1{{seconds} seconde} other{{seconds} secondes}})
0.4.2    Tout effacer (maintenez {seconds, plural, =1{{seconds} seconde} one{{seconds} secondes} other{{seconds} secondes}})
```

How the app renders the 0.4.2 output at run time: unverified (no Flutter run was made).

Whether the owner's window still runs 0.4.2: unverified. 0.4.3 was installed at 6:48 AM on 2026-12-04, 0.4.2 is listed in `.obsolete`, and `%LOCALAPPDATA%\saropa-translate\tool.json` points to 0.4.3. A `jupiter-tablet` log written at 8:27 AM names 0.4.2 paths.

Immediate action: reload the VS Code window (Developer: Reload Window) so 0.4.3 or newer runs, before pressing any Fix button.

With 0.4.3 modules and the same files at 9:07 AM: 91 broken rows (86 plural, 4 formatting, 1 placeholder), 57 repairs (30 `fr`, 27 `pt`), 34 skipped (18 `no_safe_fix`, 16 `plural_needs_words`). None of the 57 has the `=1` plus `one` shape. The repository's `repair jupiter-tablet --preview --json` gives the same 57 and 34.

---

## User impact

- The owner cannot give the known problems to an AI without running two commands and joining the results by hand.
- "Fix" reads as "translate again". It is not. The owner has to ask what the button does before pressing it.
- One click writes every offered fix, including every fix marked "Read before writing".
- Rows without a fix do not say why they have none.
- In a window running 0.4.2, the primary button writes the doubled plural forms described above.

---

## Reproduction

1. Open the `jupiter-tablet` folder in VS Code with Saropa Translate installed.
2. Open Audit > Problems.
3. Read the headline, the primary button and the line under it.
4. Look for any control that exports, copies or saves the list. Check the toolbar, the action bar, a selection of rows, and a row's **...** menu.
5. Hover or read around **Fix** and **Fix 100 Broken Texts** for any statement of what they do. Press one and read the confirmation.
6. Find a broken row with no **Suggested** line and look for the reason.

| What was quoted (9:01 AM check) | Value |
|---|---|
| Headline | Broken texts need fixing |
| Primary button | Fix 100 Broken Texts |
| Line under it | 10 more broken texts have no safe fix. Edit them below. |
| Secondary button | Hide Known Problems |
| Chips | Broken 110, Warnings 465, Missing 21, Unused 3 |
| Groups quoted | Placeholder changed (1), Plural forms broken (105); the other 4 broken rows are formatting |
| Row buttons | Fix, Edit, It's Fine, Allow This Difference, Open in Code, ... |
| Tabs | Overview, Problems, Issues, Reports |

No model, translation or `health` run was made for this report.

---

## Current and expected behavior

| # | Subject | Current | Expected |
|---|---|---|---|
| 1 | Give the list to an AI | No export or copy on Problems | One click writes one file an AI can work from |
| 2 | Reports > Export Report | Report of the newest audit file; no suggested fixes; fewer warnings than the screen | Same counts as the screen, or a statement of what is left out |
| 3 | Command line | Two commands, hand join | One command writes the same file |
| 4 | Meaning of Fix | Not stated on screen | The screen says Fix edits by fixed rules and does not translate again |
| 5 | Undo after Fix | No Undo on the result line; restore is on another screen | Undo beside the result |
| 6 | "Read before writing" | The bulk button writes those too | The bulk button writes only fixes that need no reading, or reading them is a distinct step |
| 7 | No safe fix | The row does not say why | Each such row states the reason and the next step |

---

## Evidence

### 1. No export on Problems

- The tab's control list has no export: `extension/src/screens/tabs/problems.ts` lines 73-97.
- The row **...** menu offers Fix, Edit, It's Fine, Always Keep (text or word), Allow This Difference, Add to Glossary, Remove, Remove Unused, Check Meaning and further places: `dashboard/js/screens/tabs/problems.js` lines 832-854.
- The action bar holds the primary button, the "no safe fix" line and Hide Known Problems (`problems.js` lines 1384-1437). A selection offers Fix, Mark as Fine, Remove, Remove Unused and Clear (lines 1440-1457).
- Hide Known Problems writes a known-problems list (`catalog_check --init-baseline`; `problems.ts` lines 1325-1333 and 1149-1157). It is not an export.

### 2. Other exports do not cover this

**Audit > Reports > Export Report** (`extension/src/screens/tabs/reports.ts` lines 328-393) writes into `<project>\reports` from the newest audit file of the project.

- Audit findings carry `resource`, `key`, `locale`, `check_id`, `severity`, `english`, `value`, `detail` (`scripts/.shared/hub/audit/c5.py` line 44). No suggestion, needs-review flag or skip reason.
- Counts in `%LOCALAPPDATA%\saropa-translate\audits\audit-20261204T140152Z.json` against the screen:

| Kind | Audit file | Screen |
|---|---|---|
| Broken | 119 hard findings on 110 distinct texts | 110 |
| Warnings | 409 soft findings on 395 distinct texts | 465 |
| Missing | 21, as per-language counts only (no text IDs) | 21 |
| Unused | 3, listed in `key_scan.unused_in_source`, not in `findings` | 3 |

- The warning gap is the old checks' results, which the audit block leaves out: `document.py` line 301 copies only `findings`; `old_findings` (lines 70-84) reach only the project check.
- The exact set of rows each report format prints: unverified.

**Run > Review > Export for a Translator** (`extension/src/screens/tabs/review.ts` lines 1185-1213) writes a CSV with language, ID, English, current translation, an empty "Corrected translation" column and file (`reviewModel.ts` lines 904-927). It exports Review's rows (held back, English changed, old engine, redone, newer check, approved, locked; `reviewModel.ts` line 40), not the Problems list. It has no problem kind, detail, suggestion or skip reason. How many of the 110 broken texts its "newer check" group holds: unverified.

### 3. Command line

The full data needs both of these, joined by hand on `problems[].id` = `repairs[].problem_id` = `skipped[].problem_id`:

```
D:\Tools\Python\Python314\python.exe d:\src\saropa_translate\scripts\translate.py health D:\src\jupiter-tablet --json
D:\Tools\Python\Python314\python.exe d:\src\saropa_translate\scripts\translate.py repair jupiter-tablet --preview --json
```

- `health` takes a folder, and it also saves a new check into the tool's data folder (`scripts/.shared/hub/cli/health.py` lines 5-10).
- Its rows are capped at 500 per severity, with short labels counted in a bucket of their own (`scripts/.shared/hub/health/document.py` line 30 and lines 106-131). `--rows-locale` lists one language, capped per severity and kind.
- Rows and chip counts differ in unit. A chip counts texts per language; a row is one (text, language, kind). The 9:01 AM check record (`health\6c22fd6bc1a53471\last.json`, counts only) holds 110 broken rows, 485 warning rows against 465 warning texts, 21 missing and 3 unused.
- `skipped[]` holds only `problem_id` and `reason_key`, no text (`scripts/.shared/hub/repair/engine.py` line 267).
- `repair --preview --json` redirected to a file from Git Bash on Windows is not UTF-8: decoding failed at byte `0xe9`, and the file reads as cp1252. `health` forces UTF-8 (`health.py` lines 154-159); `repair` uses `_common.print_json` without it (`cli/_common.py` lines 138-140; `cli/repair.py` lines 106-108). The extension sets `PYTHONIOENCODING=utf-8` (`extension/src/pageGate.ts` line 120). Behavior with a suggestion in a non-Latin script from a plain console: unverified.
- Two commands from different tool versions give rows that do not match (110 rows from 0.4.2, 91 from 0.4.3 on the same files).

### 4. What Fix does, and what the screen says

Fix is deterministic. No model runs (`scripts/.shared/hub/cli/repair.py` lines 1-15; `repair/engine.py` lines 227-238; `repair/fixes.py`). It has three repairs: rename a changed placeholder back, put a lost placeholder back, and add or rewrite a plural form. Each result is re-checked, then written through the normal write path with a backup, as a `rule` value. It never translates again.

On screen:

- Confirmation: "Write {count} fixes to {languages}? A backup is kept." (`problems.ts` lines 641-653). No mention of rules, models or review flags. The backup is not named until the result line (lines 729-745).
- Row button label "Fix"; its accessible name adds only the row (`problems.js` lines 969-975).
- Row line "Suggested" with the new text and, when flagged, "Read before writing" (`problems.js` lines 936-940).
- HEAD's plural group line says "Use Fix where shown. Otherwise write the form with Edit" (`problems.en.json` line 76). No string states that Fix does not translate again.
- "no model" is only in the command-line help (`scripts/.shared/hub/l10n/locales/en/repair.json` line 2).

### 5. Undo

- Problems offers Undo only after It's Fine and Keep in English (`problems.ts` lines 155-158 and 1017-1083). The Fix result line has none (lines 729-745).
- A restore does exist in the UI, on Run > Review, section **Restore From Backup** (`dashboard/js/screens/tabs/review.js` line 289; `review.ts` lines 649 and 704), and on the command line (`translate.py restore <project> --run <id> [--apply]`, `cli/restore.py` lines 1-17). The Fix result names the backup folder but not that section, and does not link to it.
- Style guide `docs/UI_STYLE_GUIDE.md`: criterion 11 (a backup or undo exists and is named) and 7.3 (the confirmation bar names the backup). The bar does not name it. Owner ruling: reversible actions run with a backup and Undo.

### 6. "Read before writing" and the bulk button

- Every plural repair is flagged: `fixes.py` line 583 (`needs_review=True`).
- The row shows the tag (`problems.js` line 940).
- The bulk button sends every shown row that has a repair (`problems.js` lines 1400-1411); `askFix` filters only on "has a repair" (`problems.ts` lines 642-648). No filter or button separates the flagged ones (`problems.js` lines 125-136).
- In both measured runs every repair offered was a plural repair and flagged: 100 of 100 (0.4.2), 57 of 57 (0.4.3). So the whole bulk write is text the screen says to read first.

### 7. Rows with no safe fix

- The line under the button gives a count only (`problems.js` lines 1412-1420).
- Skip reasons exist: `repair/engine.py` lines 227-238 and 267; texts in `scripts/.shared/hub/l10n/locales/en/repair.json` lines 10-15.
- The extension drops them. `buildRows` reads `repairs.repairs` only (`extension/src/screens/tabs/problemsModel.ts` lines 446-466); nothing reads `skipped` into a row. A row shows the check's "Found" detail (`problems.js` lines 964-966), not why there is no fix.
- With 0.4.3 this hides the 16 `plural_needs_words` rows' specific instruction ("Write this form with Edit, or translate the text again.").

---

## Attribution Evidence

```bash
grep -rn "repairApplyArgs\|function exportReport\|function exportForTranslator" extension/src --include=*.ts
# extension/src/screens/tabs/problems.ts:697:      script: "translate", args: repairApplyArgs(projectArg(ctx), file), log: "always",
# extension/src/screens/tabs/problemsModel.ts:689:export function repairApplyArgs(project: string, selectFile: string): string[] {
# extension/src/screens/tabs/reports.ts:329:async function exportReport(ctx: TabContext, format: Format, files: IncludeFiles): Promise<void> {
# extension/src/screens/tabs/review.ts:1186:function exportForTranslator(ctx: TabContext, args: unknown): void {

grep -n "ROW_LIMIT = \|def _preview" scripts/.shared/hub/health/document.py scripts/.shared/hub/cli/repair.py
# scripts/.shared/hub/health/document.py:30:ROW_LIMIT = 500
# scripts/.shared/hub/cli/repair.py:97:def _preview(args, project: ProjectRef, select: list[str] | None) -> int:
```

---

## Root Cause

1. The export was never built. The Problems view model joins the check and the repair preview for drawing only, and no control or command writes that join to a file.
2. The Reports export is built from the audit block, which has neither the old checks' warnings nor any repair data.
3. The screen's strings describe the problem kinds and the backup, never the method of Fix.
4. Repair `skipped[]` is read by the extension's check but never carried into the row view.
5. `needs_review` is carried to the row as a tag only; no selection or confirmation logic reads it.

---

## Suggested Fix

### A. Export for AI on Problems (primary request)

**Control.** A secondary button **Export for AI** in the Problems action bar (the tab keeps one primary button, style guide criterion 3). With a selection, the same button exports the selected rows. No dialog.

**Scope.** Next to the button, a picker with a default: **Shown problems** (current chips, language, kind, search and known filter) or **All problems**. Default: shown when a filter is on, else all. The result line states which was written.

**No cap.** The export is built from the uncut rows of every severity, never from the screen's 500-row list. If any limit is ever added, the file and the result line state the limit and the number left out.

**Same snapshot.** Problems, suggestions and skip reasons come from one run of one tool version over one read of the files. The export changes no project translation file and runs no model.

**Output.** Into `<project>\reports\` (the tool's own reports folder for a read-only project), as one UTF-8 JSON file that holds the instructions and the problems:

| Field | Content |
|---|---|
| `generated_at`, `tool_version`, `validator_version`, `project`, `scope`, `filters` | What the file is |
| `counts` | Per kind of severity: texts (the chip number) and rows. Must equal the screen for the same filter |
| `instructions` | Plain text for the AI, below |
| `problems[].id` | Problem ID |
| `problems[].language`, `locale` | "French", `fr` |
| `problems[].key`, `file`, `line` | Text ID and translation file, project-relative |
| `problems[].kind`, `severity`, `checks`, `detail` | What was found |
| `problems[].english`, `current` | `current` is null for a missing text |
| `problems[].suggested` | Rule-based fix, or null |
| `problems[].needs_review` | True when the suggestion must be read |
| `problems[].skip_reason` | Plain sentence when `suggested` is null on a broken row, else null |
| `overrides` | Empty list for the answers, in the import format |

Unused texts are listed with ID and file and need no translation. Absolute paths, secrets and the owner's details stay out of the file.

**Instructions in the file** must say: keep every placeholder, tag and plural block; give each plural form the language needs, with the right word endings; never keep both `=1` and `one` (or `=0`/`zero`, `=2`/`two`) in a Flutter plural; follow the project's register and glossary (include both in the file); answer only in `overrides`; leave out any text that is already right and say why separately.

**Path back in (exists).** Run > Review > **Import Corrections...** already accepts a `.json` file of the form `{"overrides":[{"locale","key","from_value","new_value","reason"}]}` (`reviewModel.ts` lines 987-1003; `review.ts` lines 193-198 and 1124-1183; `cli/import_overrides.py`; `write/import_overrides.py`). It previews with `--dry-run`, asks inline, validates each value, leaves out texts changed since the export, and keeps a backup. `from_value` is the exported `current`. The export's file must be accepted as it is once `overrides` is filled; extra top-level fields are ignored by both readers.

Needed around that path:

- A link from the Problems result line to Import Corrections, or the same control on Problems.
- Imported values are recorded as `manual`, actor `owner`, and protected (`write/import_overrides.py`, `manual_provenance` and `_apply_one`). AI answers must not be recorded as a person's own text without saying so: add an origin choice (default: AI) with its own provenance, as a picker.
- The override rows carry no file, so one answer applies to every file that holds that ID in that language. State this in the instructions, or add an optional `resource`.
- Refused, drifted and conflicting rows must be listed by ID with the reason, not only counted.

### B. Command line

A subcommand of the existing entry script (no new file in `scripts/`), with its code in `scripts/.shared/`:

```
translate.py problems_export <project> --out FILE [--severity S] [--kind K] [--locale TAG] [--search TEXT] [--include-known]
```

The button runs this command, so every function is on both sides. Also force UTF-8 on stdout in `_common.print_json` or in `repair`, as `health` does.

### C. Say what Fix is

- Under the primary button: "Fix edits the text by fixed rules. It does not translate again. A backup is kept."
- The confirmation names the same, the backup, and how many fixes are marked "Read before writing".
- A broken row that Fix cannot repair names **Edit** as the next step; where translating again is possible, say so on the row. Whether a per-row Translate Again is wanted for non-held broken rows: owner's choice, offered as a control with a default.

### D. Undo

An **Undo** button on the Fix result line that restores exactly that run (`restore <project> --run <id> --apply`, limited to the texts written), and keeps working after the next check.

### E. "Read before writing"

The primary button writes only fixes with `needs_review` false. Flagged fixes get their own action, labeled with the number (for example **Review 57 Plural Fixes**), that shows each before and after with per-row ticks before **Write**. When every fix is flagged, that action is the primary one.

### F. No safe fix

Carry `skipped[].reason_key` into the row and show its sentence under "Why", with the next step. Make the line under the primary button filter to those rows.

### G. Old-window protection

When the running extension is older than the installed one, Problems shows that with a **Reload Window** button beside it and disables every Fix button until then (rule 7.11: the warning carries its fix).

---

## Acceptance criteria

- [ ] One click on Problems writes the export; the result line shows scope, counts, the file name and **Open File**. No dialog.
- [ ] With no filter, text counts in the file equal the four chips; with a filter or a selection, they equal what the screen shows.
- [ ] A project with more than 500 rows of one severity exports every row.
- [ ] Every row has language, ID, file, kind, severity, English, current translation, suggestion or null, needs-review flag, and a skip reason for each broken row without a suggestion.
- [ ] The file contains the instructions, glossary and register, is UTF-8 for every script, and holds no absolute path.
- [ ] The same file with `overrides` filled imports through Import Corrections: preview first, backup kept, refused rows listed with reasons, origin recorded as chosen.
- [ ] The command writes a byte-identical problem list for the same filters (timestamp aside), writes no project translation file and runs no model.
- [ ] Problems states that Fix does not translate again, before the click.
- [ ] Fix results offer Undo that restores that run.
- [ ] No single click writes a fix marked "Read before writing" without it having been shown for review.
- [ ] Every broken row without a fix shows why and what to do.
- [ ] Every new string is in the string bundle, in plain words (style guide 3.3), and the banned-word test passes.
- [ ] Every warning on the tab is listed in the hand-over with its fix (rule 7.11); the control inventory test covers the new controls.
- [ ] Tests import `_isolation` first and use fixtures; only the test files covering touched files are run.

---

## Reproducer

Cached values only; no engine was run.

| English | Locale | Engine | Produced (0.4.2 repair) | Expected |
|---|---|---|---|---|
| `{count, plural, =1{1 feed} other{{count} feeds}}` | `fr` | repair (rules) | `{count, plural, =1{1 flux} one{{count} flux} other{{count} flux}}` | No `one` beside `=1` |
| `{count, plural, =1{1 unread message} other{{count} unread messages}}` | `fr` | repair (rules) | Value `=1{{count} message non lu}` listed as broken by the 9:01 AM check ("count: fr needs ['one']"); HEAD's validator reports no broken finding for it | One verdict per tool version, and the screen running the current one |

---

## Changes Made

None. Report only.

---

## Tests Added

None.

---

## Commits

- (none yet)

---

## Environment

- saropa_translate commit: `504e7c7f`
- Python version: 3.14 (`D:\Tools\Python\Python314\python.exe`)
- Installed extensions: 0.4.2 and 0.4.3
- Ollama: not used
- Consumer project and target path: `jupiter-tablet`, `D:\src\jupiter-tablet`, `lib/l10n/app_{tag}.arb` (read only)

---

## Closing (2026-12-13)

Every part of the suggested fix is on main (checked 2026-12-13):

- A, B: Export for AI on Problems and `translate.py problems_export` (`scripts/.shared/hub/problems_export/`, `cli/problems_export.py`): every row, no cap, instructions, glossary and register in the file. Import Corrections sits on Problems (`problems.ts` `importCorrections`) and `import --origin person|ai` records AI answers as AI (`write/import_overrides.py` `ORIGIN_AI`).
- UTF-8: `cli/_common.print_json` switches stdout to UTF-8 for every JSON command.
- C: "Fix edits the text by fixed rules. It does not translate again. A backup is kept, and Undo appears here." (`dashboard/strings/problems.en.json` `problems.primary.explain`, `problems.button.fix_tip`).
- D, E: one Fix N Problems button applies only rule fixes that need no reading (`problemsModel.ts` `byRule` filters `needsReview`), under one backup set with one Undo (`ea98104`).
- F: skip reasons reach the row (`problemsModel.ts` `skip: { reasonKey, reason }`).
- G: an older running window is detected and offered Reload Window (`extension/src/outdated.ts`).
