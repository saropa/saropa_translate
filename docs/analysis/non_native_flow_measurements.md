# Non-native fix flow: Phase 0 measurements

Read-only. No model, translation or write into any project. Inputs: `bugs/lints.json` (303 rows), the project's English source strings, the code named below. Scripts were throwaway, kept in `d:\tmp\` (`phase0_brand3.py`, `phase0_cand.py`).

## 1. Brand rows (`dnt.count`): 36 rows

Test used: normalize value and term (Unicode NFKC, drop format/mark/space characters, case-fold); a row is a "variant" when the normalized term is in the normalized value the English number of times.

| Class | Rows | ar | fr |
|---|---|---|---|
| Variant (case, spacing, joiner) | 0 | 0 | 0 |
| Term absent from the value (English has it, value 0): dropped or reworded | 30 | 11 | 19 |
| Value has the term, English source text has none (value 1, English 0): translation no longer matches the source | 3 | 1 | 2 |
| Count differs but value is not zero (English 2 / value 1; English 1 / value 2) | 3 | 1 | 2 |

Result: 0 of 36 are case, spacing or joiner variants. The safe `restore_brand_term` rule would fix 0 of the 36 present rows. 33 of 36 have the term entirely absent or the translated sentence no longer matches the source sentence, so the fix is a retranslation or a hand edit of the whole sentence, not a term replacement. The 30 absent rows cannot be split into transliterated versus dropped by a script, because a transliteration is also "absent" in a Latin match. Read by eye, the Arabic and French values printed in the run are shorter rewrites with no brand-like word in the place of the term (example: `jobs.unavailable` fr drops the second sentence that held "VS Code"); the split by eye is not a verified count.

Terms: Saropa Translate 21 rows, VS Code 8, Ollama 5, Saropa 2 (36 in total).

Consequence for the plan: decision 2 stays as the owner ruled, but the measured gain is 0 rows. The rule has no current rows to fix.

## 2. Backup run needs a write: confirmed by reading, not by running

`scripts/.shared/hub/write/backup.py:104-130` (`ensure`) creates the backup folder, copies the file and writes a manifest (`:145-151`) under the hub's backup root. A restore point therefore writes into the tool's data folder, never into the project. It cannot be taken without that write. Plan consequence: the brief step that makes a restore point is a write to the tool's own folder and needs no project approval gate for the copy itself; the AI tool's later edits to project files are the project's change. Not executed in Phase 0.

## 3. Dashboard parity (`dashboard/js/screens/tabs/problems.js`, 3445 lines)

Matches per feature name, extension `problems.ts` vs dashboard `problems.js` (case-insensitive line counts): revertEnglish 6 / 4, keepWord 3 / 4, allowDiff 3 / 7, retranslate 8 / 6, importCorrections 6 / 2, "Export for AI" 4 / 3, "Copy for AI" 4 / 1, meaning 11 / 11. The dashboard has the same row actions and the same AI labels, so Phase 5 applies. Warning sites (`"warn"` lines): extension 50, dashboard 12. The dashboard warnings were counted, not itemized: the per-warning list for the dashboard is unverified.

## 4. UI_STYLE_GUIDE sections 2, 5, 7: read in full

Constraints that bind the plan: one blue button per tab and only the first unmet step blue (5.2, 7.11); rows carry text buttons, never boxed ones (5.2); the sidebar badge is plain information with no color, and a tab with no badge is allowed (2.2, 5.4); flat layout, no boxes, about six controls per opened section, extra content in a labeled expander (5.3); one fact marked once (5.4); one click then Undo (7.3); results and errors in the clicked card (7.14, 7.15); nothing opens or moves by itself (7.16); a check writes nothing (7.10). No rule forbids a fourth tab under Check; the tab list in 2.1 names Problems, Reports, Logs, so the guide text needs the new tab added in Phase 6.

## 5. Existing do-not-translate list (for decision 8)

See the plan's "Existing brand list" section for file:line citations.

## 6. Candidate words from the English source strings

Corpus: 59 files (hub `l10n/locales/en/*.json`, `dashboard/strings/*.en.json`, `extension/package.nls.json`), 7,105 strings, placeholders and tags removed.

- Capitalized words not at a sentence start: 377 distinct, 2,995 occurrences. 195 distinct have 3 or more uses; 118 have 5 or more. 188 of the 195 are not in the default list. The top ones are ordinary UI words (English 279, Translate 101, Again 87, Setup 66, Texts 61), so frequency alone is not a brand signal: it would suggest nearly every button label.
- Of the 377, those with 2 or more uses that never appear in lowercase anywhere in the corpus: 30 (Recycle, Recovery, Portuguese, Sysmem, Australian, Scheduler, Mac, Explorer, Markdown, Apple, Silicon, Homebrew, Lints, ...). Still mostly ordinary words and language names: the corpus is too small to prove a word is not ordinary.
- Identifier-like tokens (uppercase inside, digit, dot, underscore, plus, hash): 245 distinct, 62 with 3 or more uses. Top: PC 175, JSON 75, llama.cpp 66, translate.py 60, VS 39, GB 39, NLLB 27, OLLAMA_MODELS 24, US 23, AI 21, QA 16, MB 15, NVIDIA 15, CPU 14, l10n 13, GPU 13, ARB 12, ollama.com 9, package.json 9. These are the real do-not-translate candidates; in capitalized words only Python 48, Windows 30, Git 13, Flutter 15 (already in the default list) read as brands.
- "Very frequent words that no language recognizes": needs a word list of ordinary words per language. None is available read-only and offline in this repo. Unverified. Without it, the identifier-like class above is the measured proxy.
- Not already in the default list (`profiles.py:21-29`): of the 62 identifier-like tokens with 3 or more uses, most (JSON, NLLB, NVIDIA, CUDA, llama.cpp, Python, Windows, Git) are absent from it.
