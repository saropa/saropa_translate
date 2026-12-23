# BUG: Check > Problems always ends "The run passed its time limit"; failure cards repeat one sentence and give no cause or next step

**Status: Partly fixed. Open: a first (cold) check of a large project can still pass the 10-minute limit once; the plural-scan stall was not reproduced; the multi-root mismatch is unproven.**

Created: 2026-12-21
Area: Tooling (extension check scheduler, Problems tab, plural_forms scan)
File: `scripts/.shared/hub/write/plural_forms.py` (line ~516 scan, ~463 `_file_fix`); `extension/src/checks/scheduler.ts` (line ~50, ~1088-1115); `dashboard/js/screens/tabs/problems.js` (line ~1818-1824, ~1924-1928)
Locales: all (first file hit is `ar`)
Severity: High (the Problems tab never produces a result for `contacts`; every failure card is unusable)

---

## 2026-12-23: project checks on contacts passed the 10-minute limit

Evidence: `reports/20261223/20261223_132306_contacts.log` in contacts. `health` stopped at 600 s twice (Ukrainian 20 of 33, Greek 25 of 33); `failed_report` and `handover plan` stopped at 600 s on "Reading the translation files".

Root cause: every command validated every text from nothing (674,435 distinct verdicts in one stopped run). Per-file results were saved only by a `health` run that reached its end, contacts had none, and `handover plan` never used them. So a stopped check kept nothing and the next one started cold. Measured alone before the fix, `failed_report` was stopped at 600 s (CPU 388 s).

Changed:
- `hub/validate/memo.py`: a second table (`full`) keeps every finding, written at least every 5 s; 64 MB SQLite page cache (1,047,101 reads before); key parts are refreshed when the brand lists change.
- `hub/health/catalogs.py`: verdicts come from that record.
- `hub/validate/loops.py`: the backtracking word-loop pattern runs only when a word comes back every one to three words.
- `hub/spans/brand_list.py`: `generation` counts in-process changes.

Saved verdicts: `<cache folder>/validate_memo-<fingerprint>.sqlite3`; for the installed extension the cache folder is `mt_cache` in the tool's data folder (`F:\Ollama\saropa-translate-data\mt_cache`). The measuring runs used a copy under `d:\tmp\perf` and wrote nothing to the real data folder or to contacts.

Measured on contacts, after (before the last change to the loop pre-check):

| Command | Cold | Verdicts saved |
|---|---|---|
| `failed_report` | 596 s | 57 s |
| `health` | not measured | 208 s first, 159 s repeat |
| `handover plan` | not measured | 116 s |

Not verified:
- Cold time after the last two changes (loop pre-check, brand-list refresh). The run labeled `final_failed_cold` (9 s) reused per-file results from an earlier `health` run, so it is not a cold figure.
- Cold `health`; expected to pass the limit once and finish on the next run.
- Full old-versus-new output comparison on contacts (the old code cannot finish there). Equality rests on tests comparing the saved verdicts and the loop pre-check with the direct calls.
- Checks running at the same time on contacts.

Option if the first run must also finish: judge the texts in several processes in `catalogs.read` (larger change).

---

## Summary

On project `contacts` the Problems tab always ends with "The run passed its time limit and was stopped." The status line freezes at "Reading lib/l10n/app_ar.arb (0 of 33)". The "Brief for AI Tool" and "Failed translations" cards then both say "could not be made: <the same sentence again>", with no cause and no next step, and the Open Log button wraps onto its own row. Separately, the VS Code Problems panel holds thousands of diagnostics that the Problems web tab does not list.

Findings 1 and 2 are verified in code. The line that actually hangs inside `ar` is NOT proven: no run was allowed during this diagnosis. Section 1.4 hands over the one command that proves it.

---

## Attribution Evidence

```bash
grep -rn "CHECK_TIMEOUT_MS = " extension/src
# extension/src/checks/scheduler.ts:50: export const CHECK_TIMEOUT_MS = 10 * 60 * 1000;
grep -rn "plural_forms.progress.read" scripts/.shared
# scripts/.shared/hub/cli/plural_forms.py:58: _common.progress(t("plural_forms.progress.read", file=item), done, total, item, step="plural_forms_read")
grep -rn "problems.failed.failed_line" dashboard/js
# dashboard/js/screens/tabs/problems.js:1820
```

---

## Reproducer

Log read: `d:\src\contacts\reports\20261221\20261221_214241_check_project.log`. It holds only the extension's failure line ("The project check took too long and was stopped.", exit 1, duration 0.0 s). It has no "Last step reached" line, so it cannot name the step that hung (finding 1.3).

| Project | Tab | Status line | Result |
|---|---|---|---|
| `contacts` (33 ARB files under `lib/l10n/`) | Check > Problems | "Reading lib/l10n/app_ar.arb (0 of 33)" | "The run passed its time limit and was stopped." |

---

## Root Cause

### 1. The timeout

1.1 Where the limit is set.
- Per command: `CHECK_TIMEOUT_MS = 10 * 60 * 1000` at `extension/src/checks/scheduler.ts:50`. It is armed per child at `scheduler.ts:292-303` (`runCheckChild`) and passed in at `extension/src/extension.ts:885`.
- Whole run: `WATCHDOG_MS = 2 * CHECK_TIMEOUT_MS` (20 minutes) at `scheduler.ts:56`. It is checked by `watch` at `scheduler.ts:1007-1020`, which calls `killKind` and aborts the run.

1.2 Which step the status line belongs to.
- The words "Reading {file}" with a file path come only from `plural_forms.progress.read` and `repair.progress.read` (`scripts/.shared/hub/l10n/locales/en/plural_forms.json:8`, `repair.json:31`).
- The project check's own labels are "Reading English" and "Reading {language}" (`health.json:13-14`). They never carry a file path. So the frozen line is not the `health` command.
- The line comes from the `repairs` check, which runs `repair --preview`, `bad_translations --check` and `plural_forms --preview` in sequence (`extension/src/checks/kinds/repairs.ts:141,153,161,194-204`). The project check triggers it.
- `plural_forms --preview` calls `scan` (`scripts/.shared/hub/write/plural_forms.py:516-534`). It sorts targets by path, so `lib/l10n/app_ar.arb` is file 0 of 33. It emits `progress(done=0, total=33, path)` at line 527 BEFORE `_file_fix` runs.
- "0 of 33" never moves because `_file_fix(ar)` (`plural_forms.py:463-513`) never returns. The next progress line (file 1) is only sent after it returns. `repair.engine.scan` (`scripts/.shared/hub/repair/engine.py:198-222`) has the same shape: it also emits before the read and validation of the first target.
- `_file_fix` does, per text, `extra_ranges` (up to three ICU parses plus `exact_spread`, lines 480 and 317-347), then `left_for_hand` (line 482), then a position-aware reload.

1.3 Why it ends as "The run passed its time limit".
- A command that ends as "timeout" gets `cause = {code:"timeout"}` from `checkCause` (`scheduler.ts:164-166`, set at `scheduler.ts:1067`).
- The watchdog branch sets the same cause explicitly (`scheduler.ts:1095`) and returns the generic line.
- The Problems tab renders `result.error.cause` through `causeCard` (`extension/src/screens/tabs/problems.ts:827`). The `timeout` case in `extension/src/causes.ts:750` was written for translation runs ("The run passed its time limit and was stopped." / "Press the button again."). The scheduler's own comment at `scheduler.ts:1114` says this wording is "for translation runs", and the child-timeout branch correctly drops the cause there (`scheduler.ts:1115`). The watchdog branch at `scheduler.ts:1095` does not. So a check that hit the 20-minute watchdog shows a translation-run sentence and a useless "Press the button again", although the same button hangs again.
- The log lacks "Last step reached" because `where` is built only when `timedOut` is true (`scheduler.ts:1101,1109`). `project.ts:66` throws a `CheckFailed` whose text is not the timeout line, and the watchdog branch (`scheduler.ts:1092`) never writes `where` at all. So the one fact that would name the step (the `current` progress, "Reading lib/l10n/app_ar.arb (0 of 33)") is missing from the log of the very failure that needs it.

1.4 What inside `_file_fix(ar)` hangs: UNVERIFIED.
- Arabic is the only language of the 33 that stalls on file 0, so the cause is specific to `ar` content or to the first file read. Candidates, none proven: a plural message with six selectors (`zero`, `one`, `two`, `few`, `many`, `other`) taking a very long path through `overlapping`, `pair_choice`, `zero_split` or `exact_spread` (`scripts/.shared/hub/validate/icu.py:185,442`, `write/plural_forms.py:102,147,263-314`); the backward whitespace walks at `plural_forms.py:293` and `:309`.
- The plural scan has no per-file or per-text time bound and no progress between texts, so any slow text looks identical to a hang.
- To prove it, the owner runs this read-only command (no model, no network, no write; `plural_forms --preview` only reads). It dumps every thread's stack after 120 seconds and exits, so the hung line is named:

```
D:\Tools\Python\Python314\python.exe -c "import faulthandler,runpy,sys; faulthandler.dump_traceback_later(120, exit=True); sys.argv=['translate.py','plural_forms','D:\\src\\contacts','--preview','--json']; runpy.run_path(r'd:\src\saropa_translate\scripts\translate.py', run_name='__main__')"
```

### 2. Cards: "could not be made: <same sentence>"

- The Failed translations card draws `t("problems.failed.failed_line", {reason: f.error})` (`dashboard/js/screens/tabs/problems.js:1820`; string `dashboard/strings/problems.en.json:401`: "The report could not be made: {reason}").
- `f.error` is the check's failure line (`extension/src/screens/tabs/problemsFailed.ts:99-100`). That line is a full sentence of the same kind: "The failed translations report could not be made." (`extension/src/checks/kinds/failed.ts:59`).
- Result: "The report could not be made: The failed translations report could not be made."
- The Brief card has the identical defect: `problems.js:1926` with string `problems.en.json:472` ("The list of texts for an AI tool could not be made: {reason}") and `handover.ts:72` ("The list of texts for an AI tool could not be made.").
- Both check kinds throw the same fixed sentence for any failure. `runFailed` and `runHandover` never read `out.reason`, `out.code` or `out.cause` (`failed.ts:70-71`, `handover.ts:91-92`). A timeout, a crash envelope and a non-JSON answer all become the one generic line, and the cause the scheduler holds (`cause`, `scheduler.ts:1067`) is shown on the Problems card only for the project check (`problems.ts:827`), not for these two cards.

### 3. Problems panel vs Problems tab

Same data source, different handling of a failed check. Both read the scheduler's `project` result.

- Panel: `PanelController.onResult` (`extension/src/problemsPanel.ts:305-339`), fed at `extension.ts:2336` (the stored result at start-up) and `extension.ts:2341` (each new result). `panelEntries` (`problemsPanel.ts:125-`) lists `doc.problems` filtered by `listedProblems`. A failed check "keeps the last good entries" (`problemsPanel.ts:325-328`): the collection is never emptied on a failure.
- Tab: `problemsBaseState` takes `projectData(result)` (`problems.ts:463-468`), which on a failed result returns only `result.lastGood?.data`. With no earlier good result in this scheduler there is nothing to draw and the card is only the failure (`problems.ts:821-831`; dashboard hides rows when `status === "failed" && !state.stale`, `problems.js:669,3671`).
- Consequence: the panel can hold thousands of entries from an earlier result (stored or earlier in the session) while the tab, whose newest result is the timeout, has no rows. Two further differences, verified: the panel is capped at 500 per severity (`problemsPanel.ts:33,148`), and it clears when the folder changes (`problemsPanel.ts:314-318`, `extension.ts:1930`).
- UNVERIFIED: why the entries are for `scripts/.shared/hub/l10n/locales/<lang>/*.json` (this repo's own catalog) while the tab status is for `contacts`. The panel's folder and the tab's project both come from `projectFolder()` (`extension.ts:1870`), so a multi-root window whose active folder changed after the panel was filled would explain it. This needs a look at the window's folders; it was not checked.
- The panel entries and the tab rows are one list by design (`problemsPanel.ts:135` says so). The defect is that a failed check shows the panel as healthy and the tab as empty, with nothing telling the person the panel's entries are from an older check.

---

## Q3: Can the owner bulk-resolve `english_left_untranslated`, `unreadable_text`, `short_label_suspicious` today?

Mapping of code to kind: `extension/src/diagnosticCodes.ts:25-27` (`english_left`, `garbage`, `short_label`).

| Mechanism | Covers these codes? | UI element |
|---|---|---|
| Fix All (safe mechanical repairs, backup and Undo) | Partly. `repair.engine.candidate` (`scripts/.shared/hub/repair/engine.py:322-366`) fixes `english_left` only for the soft checks `english.bracketed` / `english.leftover` through `gloss_fix` or `code_token_fix` (`engine.py:294,358-360`). `unreadable_text` (kind `garbage`) is fixed only when its checks are loop/repeat checks (`LOOP_CHECKS`, `engine.py:319,345-348`). `short_label_suspicious` has no repair. | Yes: "Fix {count} Problems" (`dashboard/strings/problems.en.json:376-377`), built from `fixAllOf` (`extension/src/screens/tabs/problems.ts:1004`, shown at `problems.js:1158-1181`) |
| Fix This Language (rule fixes, then briefs for what is left) | Same rule coverage as above; the rest goes to briefs | Yes: "Fix This Language" (`problems.en.json:530`) |
| Brief for AI Tool, then Check Result | Yes, any text no rule can fix, per language | Yes: `problems.en.json:471-510` |
| Queue for Next Run (marks still-open texts for the next translation run; the run needs the owner's go-ahead) | Yes | Yes: "Queue for Next Run" (`problems.en.json:502`) |
| Retranslate (`run --level failed`, safe repairs first; list built by `scripts/.shared/hub/repair/retranslate.py:30-50`) | Yes, for texts whose level is failed | Yes: "Retranslate" (`problems.en.json:384`) |
| Park (`scripts/.shared/hub/translate/parking.py`, `.saropa/translate/parked.jsonl`) | Parking is written by the run ladder when a text cannot be translated safely, not chosen by a person. No command or button parks a chosen set of problems. | No |
| It's Fine (keep a text as is) | Yes, per row only | Per row only (`problems.en.json:246`). No bulk "It's Fine" for a code or a language. The only bulk keep is "Accept All as Translated" for the left-out rows of an imported fix file (`problems.js:3830`). |

Gap: there is no bulk "keep as is" or "park" for a rule code (for example all `short_label_suspicious` in a language). The thousands of diagnostics in the panel cannot be cleared except by the AI-brief flow, by Retranslate (which needs a model run and the owner's "run it"), or one row at a time with It's Fine. While the project check times out, none of these screens has rows to act on, so the tab gives no way to resolve them at all.

---

## UI error-rule violations on this screen (rules in `CLAUDE.md` "UI errors" and `docs/UI_STYLE_GUIDE.md` 7.11)

1. Duplicated sentence: `problems.failed.failed_line` and `problems.brief.list_failed` put a full sentence into a "could not be made: {reason}" frame (findings in section 2).
2. No plain why or what-to-do: the card says what failed but gives no why ("The run passed its time limit" is the translation-run wording, `causes.ts:750`) and the fix "Press the button again" repeats the action that hangs. A failed Problems check also offers a generic fix ("Save the translation file again, or use Try Again", `problems.ts:826`) that does not apply to a timeout. The check's own timeout wording (`timeoutLine`, `scheduler.ts:175-178`: what failed, why, when it reruns, what to do) exists and is the right text, but the watchdog branch does not use it.
3. Wrapped Open Log button: the failure line is a `.pr-line` (`dashboard/css/tabs/problems.css:114-119`), a 3-column grid (`minmax(64px,max-content) minmax(0,1fr) auto`). The line puts four children into it (status node, text, the Open Log + Copy Path pair, and Try Again; `problems.js:1819-1824`, `1925-1929`, with the pair made by `withCopyPath`, `dashboard/js/screens/kit.js:465-486`). The fourth child wraps to a new row, and the two-button pair is squeezed into the `auto` column.
4. Not every file is clickable in the sentence: the card names "report" and "list" but not the log by name or path in prose; the log is reachable only through Open Log, which is missing from the card when `logRef` is null (`problems.js:1821`, `1927`). A failure with no log shows neither a log nor a path.
5. The raw status text "Reading lib/l10n/app_ar.arb (0 of 33)" is a path in prose and is not clickable.
6. Warning-with-fix check: the failed state has Try Again (`retryButton()`, `problems.js:1824`), so it passes; the rule violations are the three above plus items 4 and 5.

---

## Suggested Fix

1. Hang: run the command in 1.4, fix the named line, and add a per-file time bound and a per-text progress line to `plural_forms.scan` and `repair.engine.scan`, so one slow file shows motion and is skipped with a named reason instead of stalling the check.
2. Watchdog branch (`scheduler.ts:1088-1096`): use `timeoutLine` and omit the `timeout` cause card (as `scheduler.ts:1115` does), and write the "Last step reached" line (`where`) there too.
3. `failed.ts` and `handover.ts`: read `out.reason`, `out.cause`, and the crash envelope before throwing, and pass a specific line (timeout, crash, no answer).
4. Strings: change `problems.failed.failed_line` and `problems.brief.list_failed` so the frame is not repeated (the reason sentence stands alone, or the frame is dropped).
5. Layout: give the failure `.pr-line` its own row layout that allows the actions to wrap as a group (a flex-wrap actions cell), so Open Log, Copy Path and Try Again sit together.
6. Panel vs tab: when the newest `project` result is failed, show the panel entries' age (or clear them), and show the tab's last good rows with the existing "last good" label; check the folder mismatch in section 3.
7. Add a bulk "It's Fine" or "Park" for a rule code in a language (needs an owner decision).

---

## Changes Made

- Hang: `plural_forms --preview` on contacts was run read-only under a 120 s limit and finished (15 s, no stall, 0 texts to fix), so the stall in the report did not reproduce. The profile showed 28,212 parses each stat-ing the brand-list settings files (58,501 stat calls, 6.5 s of 24 s). On a busy disk (several children reading hundreds of MB of state) each stat queues, which fits a scan stuck on its first file. `scripts/.shared/hub/spans/brand_list.py` now stats at most once a second (`_STAMP_TTL`), and a save in the same process clears the memo. Same scan: 24.1 s to 9.8 s. Not proven: that this was the exact stall.
- Watchdog branch uses the check's own timeout line, no translation-run cause card, and writes "Last step reached" (`scheduler.ts`, `failureReason.ts`).
- `failed.ts` and `handover.ts` pass a specific reason; the cards show it once; Open Log, Copy Path and Try Again sit in one wrapping group.
- Problems tab and panel show the same findings after a failed check; the card says the rows are from an earlier check.
- Keep All as They Are for `english_left`, `garbage`, `short_label` (`findings accept --all --kind`), with Undo; no `short_label` repair (no deterministic safe fix).

## Not Done

- Multi-root/project mismatch (section 3): no code path found that mixes folders; needs the window's folder list.
- The panel shows no age for held entries; a failure shows the tab's last good rows or clears.
- No per-file time bound or per-text progress in `plural_forms.scan`.
- The status-line path ("Reading lib/l10n/app_ar.arb") is not confirmed clickable.

## Tests Added

`test_brand_list.py` (stamp window), `test_keep_all_kind.py`, `checks.watchdog`, `checks.failure_reason`, extended `checks.stop`, `problemsPanel`, `problems.controller`.

## Environment

- saropa_translate branch: main
- Python: `D:\Tools\Python\Python314\python.exe`
- Consumer project: `contacts` (`D:\src\contacts`, 33 ARB files)
- Nothing was run: no check, translation, model, NLLB or Ollama command; `SAROPA_TRANSLATE_OWNER_GO` not set.
