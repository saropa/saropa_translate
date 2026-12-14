# More automatic fixes for the 245 issues with no correcting button

Scope: read-only analysis of the 245 rows of `bugs/lints.json` that `docs/analysis/issue_fixability_303.md` lists as having no correcting button (brand 36, placeholder extra 23, placeholder lost 32, markup 2, english 68, label.infinitive 50, length.ratio 27, script.wrong 7). Owner requirement: developers do not read the target languages, so the tool fixes what it safely can with no language skill. No code was changed, no model or translation ran, nothing was installed, no test ran, and the hub validators were not executed.

## How this was checked

- Each of the 303 rows was joined to its locale file (the `resource` path) and to the English source (`*.en.json`, `locales/en/`, `bundle.l10n.json`, `package.nls.json`) by key. All 303 resolved. The 245 were split by the message text each check prints (counts match the 303 analysis).
- Every one of the 245 stored values and its English was read. Rule outcomes were simulated in throwaway scripts in `d:\tmp\` (`an_*.py`). A simulation checks only what it names (placeholder multiset, brand count, regex result). It is not the hub validator run. "Re-validate" below means the existing `engine.revalidate` step every repair already goes through; that run is unverified for the new rules because none are built.
- Git history of the English files (`git log -S`) was read for the stale-translation finding in class 1.
- Anything that rests on my reading of French or Arabic rather than a mechanical check is marked "unverified".
- A rule is called language-free when it looks only at placeholders, punctuation, code tokens or the English text. A rule that needs one fixed word or ending of the target language is called table-based and listed as such.

## Two findings that change the plan

1. `plans/non_native_fix_flow.md` decision 7 and Phase 2 revert `script.wrong` rows to English. Of the 7 rows, 5 are correct Arabic sentences around Latin command text (false positives) and 1 more is a correct sentence with a broken command. Only 1 is a real wrong-script text. Revert would destroy 6 good translations. Fix the checker, not the text (class 8).
2. The example in the request, `fr/storage.json` `storage.col.fs` (English 2 characters, French 19), is a `length.blowup` row, not one of the 245. `Système de fichiers` is a correct French value; the limit is `4 x 2 + 10 = 18`, the value is 19, a false positive by one character. The row of this key inside the 245 is Arabic (`length.ratio`), and its value `النظام المالي` reads as "financial system", not "file system" (unverified, my reading of Arabic): a real mistranslation that a length rule change would hide.

## Class 1. parity.count, extra placeholder (23 rows)

Real values (all 23 read). The English text was rewritten after the translation was made, so the translation is stale. Evidence: English `after_run.result.failed` was "Failed with exit code {code}" and was changed to "Failed. The step's log shows why." in commit 2137513a; `hub/after_run/runner.py:246-252` calls `t("after_run.result.failed")` with no `code` argument, so the stored `{code}` has no value at run time and prints raw or raises (`str.format`). Same pattern for `after_run.result.check_failed`, `after_run.result.code` (caller passes only `meaning`, runner.py:246), `translate.head.waiting.*` (English dropped `{count}` because the fold shows a count pill) and `review.generator` (caller appends the file list itself, review.js:935). So the extra token is a leftover from older English, never a swapped or renamed token. Whole-token deletion is safe for parity; it is safe for meaning only where the token's surroundings are a separable lead-in, a parenthetical, a trailing list after a colon or a bare count.

Rule (4 structural forms, each language-free, each applied only when the result's placeholder multiset equals English):
- S1 (4 rows): the token sits inside parentheses: delete the whole parenthetical and the space before it. `Problèmes trouvés (code de sortie {code})` becomes `Problèmes trouvés`; `une attention ({id}).` becomes `une attention.`
- S2 (2 rows): English ends with a colon and the value ends with `: {token}`: delete the token, keep the colon (`review.generator`; the caller appends the list).
- S3 (4 rows): the token is a bare count (`{count}`, `{n}`): delete it, collapse spaces, capitalize the first letter only if English starts with a capital and the value's first letter is lowercase (`translate.head.waiting.*`). Grammar of the remainder: unverified.
- S4 (4 rows): the value is `lead-in containing the token : rest` and `rest` starts with English's first placeholder or equals English: drop the lead-in (`benchmark.trial.preview.summary` becomes `{ok} prêt à l'emploi, ...`; `after_run.result.code` becomes `{meaning}`, identical to English).

Simulated result: 14 of 23 pass (S1 4, S2 2, S3 4, S4 4), each reaching English's placeholder set. Why safe: only text next to the token is removed, and only in the four shapes where the removed span is delimited by punctuation or parentheses; nothing is invented. What could go wrong: S3 leaves a grammatically thin phrase (`Textes sont en attente de traduction`), so mark `needs_review`; backup and Undo as every repair. After applying: re-run the project check; parity.count must be gone and no new finding on the row. Dependent rows: `settings.setup.other` is also a brand row (class 3): after S1 the brand row stays open.

Stays (9 rows): the token is inside a rewritten clause, so deleting it leaves a dangling phrase: `engines.llamacpp.download` (`{quant}`, 2), `engines.llamacpp.pc` (`{card_gb}`, 2; the value also holds a second extra token `{card}` that the check did not list: unverified why), `engines.llamacpp.upgrade` (`{min}`, 2), `reports.readme.new_table` (1), `after_run.result.failed` (2). These go to Brief for AI Tool (rewrite the sentence to match the current English) or Retranslate. The safe stopgap with no language skill is Revert to English.

## Class 2. parity.count, lost placeholder (32 rows)

Real values (all 32 read). Rows split three ways:
- Short labels where the English token is the last item and the value dropped it (`Download {version}` to `Télécharger`; `Download {version}, {size}` to `Télécharger`; `Get License Text for {version}`; `Open Problems for {language}`; `Start Step {step}`): 10 rows.
- Short labels where the token is mid-label and a name (`Export {language} Report`, `Review Waiting {language} Texts`): 4 rows.
- Sentences whose translation was rewritten and no longer parallels the English (the "below" notes in `settings.reason_note.*`, `settings.setup.note`, `problems.bad.text.*`, `engines.action.use_language`): 18 rows.

Rule (language-free position from English, labels only): for a label of at most 6 words with no sentence punctuation, append the missing token(s) at the end of the value, in English order and with English's separators (`Télécharger {version}, {size}`). Conditions: English's text from the first missing token to its end holds only missing tokens and punctuation (tail form, 10 rows), or the single missing token is a name-like token (`{language}`) in a mid-label position, where it is appended at the end (4 rows). Excluded: target languages whose label word order puts the object last (not ar, fr); keep a per-language off switch. Simulated result: 14 of 32 reach English's placeholder set. The existing `restore_lost_placeholder` needs a punctuation neighbor and skips these as `ambiguous_position`; this extends it to label tails only. The plan's rejection of an "edge-anchored" rule for all rows stands for sentences: the simulation also passes 6 sentence rows (`reason_note.alerts_off`, `approval_refused`, `unattended`, both languages) syntactically but the result is nonsense (`...pour les réactiver {setting}.`), which is why the 6-word label guard is part of the rule.

Why safe: the token's slot in the English label is the end, and a label has no other clause the slot could belong to. What could go wrong: a missing preposition (the French license-text label ends in the bare token), and a language that places the name elsewhere. Mark all 14 `needs_review`; grammar unverified. After applying: re-run the check; parity.count must clear. Mid-name rows (`Exporter le rapport {language}`) are the weakest: understandable, not idiomatic.

Stays (18 rows): the 12 "below" notes, 4 `problems.bad.text.*` (the count was spelled as a word), 2 `use_language`. Brief for AI Tool kind "Placeholders" or Retranslate. Revert to English is the stopgap.

## Class 3. dnt.count, brand missing (36 rows: ar 13, fr 23)

Real values (all 36 read). Transliteration check: 0 of 13 Arabic values hold a transliterated brand (searched common forms of Saropa, Ollama, Visual Studio, VS Code); French keeps Latin script. Split by what happened:
- Replaced by a generic noun, once, in the same position: 10 rows. French `l'outil` and Arabic `الأداة` ("the tool") stand where English has `Saropa Translate` (`problems.bar.copy`, `review.bar.copy`, `review.narrow.source.hub`, `languages.git.history`, `overview.save.read_only`, ar and fr).
- Extra brand in the value that English no longer has: 4 rows. Two are clean mid-sentence (`reports.unavailable.other`: `Quelque chose Saropa manque`), two are not (`unavailable.no_tool.why` ends `dans VS Code`; `engines.ollama_down` holds a command that changed).
- Sentence shortened or rewritten, the clause with the brand is gone: 22 rows (`jobs.unavailable`, `engines.node.ollama.outdated_detail`, `overview.prereq.*`, `translate.unavailable.*`, `llamacpp.download.not_listed`, `settings.row.a20.about`, `config.run.backgroundWhenIdle`, `projects.note.open_failed`, `settings.setup.other`, `finish.history.title` plural "tools", ...). No brand position is recoverable.

Rules:
- B1 table-based (10 rows): when the value holds fewer brand occurrences than English by exactly 1 and exactly one occurrence of the target language's generic tool noun (fr `l'outil`, ar `الأداة`), replace that phrase with the brand. `de l'outil` becomes `de Saropa Translate`. The table is two entries for ar and fr; every other language needs its own entry, supplied once by the tool, not by the developer (not language-free). Simulated: 10 of 10 reach English's brand count.
- B2 language-free (2 rows): the brand is an extra occurrence between two words (not before final punctuation): delete it and one space. Simulated on `reports.unavailable.other`, ar and fr. The version of `unavailable.no_tool.why` is excluded by the "not before final punctuation" condition.

Why safe: B1 changes only a noun for the product name in the position English holds it; the brand check itself then confirms the count. What could go wrong: the generic noun may refer to a different tool in some string (none in these 10); Arabic agreement (`يحتفظ Saropa Translate`) is fine because the name has no gender. Mark `needs_review`. After applying: `dnt.count` must clear on the row, and the validators must pass. `finish.history.title` ("tools", plural, ar and fr) is not covered by the single-noun table: unverified.

Stays (24 rows): Brief for AI Tool kind "Brand names" (terms listed byte-exact) or Retranslate. The brand-masking work in Phase 7 prevents the loss on the next run; it does not repair stored values.

## Class 4. markup_broken, domain span (2 rows)

`finish.no_git.body`, ar and fr: the value keeps `git-scm.com` that English dropped (`Installez Git depuis git-scm.com, puis`). Deleting the domain leaves a dangling `depuis`; there is no language-free way to take the preposition with it. Stays 2: Brief or Retranslate. Alternative that is not a translation fix: put the domain back into the English source (a source decision, not scoped here).

## Class 5. label.infinitive (50 rows, all French)

`format.py:225-246`: the check fires for an English label of 1-3 words whose first word is in `_LABEL_VERBS`, when no word of the value ends in `er|ir|re|oir`. Real values (all 50 read; 14 of the 50 rows are 7 strings that appear twice, once by key and once by English text in `bundle.l10n.fr.json`).

False positives caused by the English side (language-free, 21 rows):
- E1 (7): the last English word is a participle (`-ed` excluding `-eed`, or `made`/`done`): `Check failed`, `Change made`, `upload failed`, `Run failed: {label}`, `Run refused: {error}`, `Check failed: {name}`. These are statuses, not buttons.
- E2 (4): the last English word is `since`, `by`, `from` or `only`: `Open since {time}`, `Stop by`, `Show texts from`, `Test Only`.
- E3 (10): the last English word is a head noun from a closed list (`date`, `history`, `options`, `log`, `size`, `preview`, `key`): `Test date`, `Download size: {size}`, `Delete Key`, `Import preview`, `Change History`, `Check options`, `Translate options`, `Install log: {path}`. The French values are correct noun phrases.
Rule: skip `label.infinitive` when E1, E2 or E3 holds. It looks only at English, so it needs no language skill. What could go wrong: an English imperative ending `-ed` or a noun-head word list that grows; the lists are closed and small. After applying: re-run the check; these 21 findings disappear and nothing else changes. Whether `Check failed` rows that were meant as buttons exist: none seen.

Table-based rewrite (15 rows, French only):
- F1 (10 rows): the first value word is a second-person-plural imperative (`-ez`, `-issez`), exclusion list `faites`, `dites`: replace with the infinitive (`Gardez {count}` to `Garder {count}`, `Filtrez la liste` to `Filtrer la liste`, `Choisissez {tag}` to `Choisir {tag}`, `Débloquez` to `Débloquer`, `Vérifiez` to `Vérifier`, `Essayez` to `Essayer`).
- F2 (5 rows): `Mise à jour` at the start becomes `Mettre à jour`; `Mise à jour de l'entrée` becomes `Mettre à jour l'entrée`.
Why safe: both are fixed morphological facts of French; the new word is a real infinitive and the validator accepts it. The check cannot detect a wrong verb, so a wrong replacement would pass: mark `needs_review`. Needs a table per language for es, it, pt; not language-free.

Stays (14 rows): wrong or loose translations the infinitive check only hints at: `finish.scm` (`Open` left in English), `finish.settings.change` (`Change Git Choices` to "Changement de langues"), `translate.summary.change_background` (to "Modification des projets"), `review.unavailable.open_overview` (`Open Translate` to "Correction dans l'aperçu"), `review.more.title` (`Import and export` to "Plus d'actions"), `command.openScreen` (`Écran ouvert` is an adjective), `reports.gate.open_problems` and `Open Problems` (`Problèmes Ouverts`), `issues.action.problems`, `command.showRunning`, `mcp.tool.key_scan.title`, `benchmark.dev.set`, and `settings.speed.button` / `Test Drive Speed` (`Vitesse d'Essai`, unverified: reads as "trial speed"). Brief or Retranslate. The first six are wrong meaning (my reading, unverified).

## Class 6. length.ratio (27 rows)

`format.py:196-206`: ratio outside 0.3-3.0, values of 12 characters or fewer not judged. Real values (all 27 read).

Upper side, 17 rows: short English words that grow in a correct translation. `Saving…` to `Enregistrement en cours...` (4), `In use` / `in use` to `En cours d'utilisation` (3), `queued` / `Queued` (2), `API keys`, `AI` to `الذكاء الاصطناعي`, `GPU busy` (2; word order reads wrong, unverified), `New table`/`{meaning}` rows with extra tokens (3, also class 1 rows), `FS` (ar, wrong meaning, see finding 2). Rule: compare against `max(len(English), 12)`: a value of at most 36 characters never trips the upper bound 3.0. Exact test: `len(value) / 3 <= max(len(English), 12)`. Simulated on the 27: exactly these 17 clear and none of the 10 others does. The blowup check already has a slack of 10 for the same reason (`format.py:15-20, 148-170`). Safe because the hard `length.blowup` check still catches echo and loops; a value of 36 characters cannot be a loop. What could go wrong: a real short mistranslation (`FS`) loses its only flag from this check; it stays visible only to a reader. After applying: re-run the check; 17 findings disappear, the 10 remain.

Optional cosmetic auto-fix, not counted: the 4 `Saving…` values end in `...` where English ends in the single character `…`; replacing the ending is deterministic and language-free.

Lower side, 7 rows (`engines.node.ollama.outdated_detail`, `languages.defaults.line`, `projects.note.open_failed`, `translate.unavailable.old_python.why`, `config.run.backgroundWhenIdle`, `llamacpp.install.no_build`, `config.run.notifyOnEnd`): the value is a stale shorter translation that lacks half of the current English. Real defects, no rule.

Stays (10 rows): the 7 above plus 3 extended stale values (`engines.llamacpp.upgrade`, `whole_too_big`, `settings.group.project_run.about`: they carry an extra sentence English no longer has). Retranslate or Brief.

## Class 7. english.leftover / english.bracketed (68 rows)

Checker code: `script.py:351-373` (words of 4 or more letters via `[A-Za-z]{4,}`, 3 or more words, 60 percent kept). Real values (all 68 read). The 63 "words kept" rows are almost all commands, flags, file names, identifiers and product names that must stay Latin.

Findings in the checker, each fixable language-free:
- `_EN_WORD = [A-Za-z]{4,}` splits accented words: `unité` is read as the English word `unit`. Use a Unicode-aware letter pattern. (Clears 1 row alone; part of the next bullet.)
- Words inside `{...}` placeholder names (`{name}`, `{metric}`) are counted as English words kept. Strip placeholders before counting.
- Code tokens count as words. Exempt: `--flags`, tokens with `.`, `_`, `/`, `@` between letters or digits, `<...>`, leading-dot file names, and a run of 2 to 3 tokens that is byte-identical in English and in the value and holds a code token or a lowercase command with a placeholder, no colon. A code token in the value is exempt only if English holds the same token, so a mangled one is not hidden.
- A short shared list of brand and technical terms exempts `Python`, `Qwen`, `NLLB`, `Ollama`, `Homebrew`, `Claude Code`, `VS Code`, `JSON`, `HTML`, `README`, `llama`. This is the one list of plan decision 8, not a second list.

Simulated on the 63 rows: code and Unicode exemptions alone clear 49; adding the term list clears 59 in total; 4 remain flagged (`finish.scm`, `settings.row.g20.label`, `Pause automatic actions`, `Unknown page. Pages: {pages}`). Two of the 59 are reclassified below because the exemption would hide a real defect (`engines.opt.registry` fr, `models.quality.row` ar), so 57 count as cleared.

Rows by outcome:
- Clearable false positive, 57 (words): commands (`translate.py ...`, `launchctl setenv`, `ollama pull`, `python scripts/translate.py ...`), flags, file names, identifiers, `Service {name} : ... Services (services.msc)` (a Windows tool name), `VS Code extensions`, `README progress table`, `Qwen, version unknown`, `Old pipeline skips Qwen`, `Claude Code session`, `Choose the Python script`. 
- Clearable false positive, 1 (bracketed): `(cwd)` in `after_run.result.no_folder` is the literal setting name the sentence tells the user to change. Rule: a bracketed English token with no vowel, or a token in the term list, is kept.
- Clearable false positive, 1 (identical): `projects.config.resource` (fr): after stripping placeholders the only word is `locales`, which is also French. Rule: not judged when fewer than 2 words of 4 letters remain outside placeholders. `render.text.placeholder` (`Placeholder {name} : {status}`) meets the same condition but `Placeholder` is English; unverified whether the project wants it kept, so it stays.
- Auto-fix by rule, 3: (a) `engines.opt.registry` fr: the value rewrote the file name to `modèle_tracked_model_registry.json`; rule: a value token that contains an English code token with extra prefix or suffix letters is replaced by the English token (`le model_registry.json`); loses "tracked", mark `needs_review`. (b) `write.undo.changed` ar: `"إلغاء" (Undo)` repeats the English term in brackets after its translation; (c) `mcp.prompt.triage_project.text` ar: `(check id)` same. Rule for (b) and (c): delete a bracketed English gloss when its text occurs in the English source as plain words and the bracket follows a non-Latin phrase. Whether `check id` is also a literal field name in the output is unverified; (c) is the weaker of the two.
- Stays, 6: `finish.scm` (real, `Open` untranslated), `settings.row.g20.label` (`Ancienne machine de traduction de pipeline`, reorders and mistranslates), `Pause automatic actions` and `Unknown page. Pages: {pages}` (correct French; `actions`, `pause`, `page(s)` are valid French words, and no language-free rule recognizes them, so they cannot be cleared: unverified, probably accept), `models.quality.row` ar (labels `locale`, `domain`, `judge` left English; unverified whether intentional in a log line), `render.text.placeholder`. Brief for AI Tool kind "Untranslated texts" for the real ones; the two cognate rows are a Keep-in-English decision.

Why safe (the exemptions): they only stop the checker from counting text that is Latin by design; no stored value changes. What could go wrong: an exemption hides a real defect in the exempted token (the mangled file name; guarded by the English-identical test above). After applying: re-run the check; the 59 findings disappear; spot-check that the 6 stay.

## Class 8. script.wrong (7 rows, all Arabic)

`script.py:326-348`: Arabic letters below 30 percent of all letters. Real values (all 7 read). The Latin letters are `translate.py` commands, flags and `llama.cpp`.

Rule: exclude from the letter count `--flags`, code tokens present in English, `{...}` placeholders and a byte-identical run of command tokens (the same exemption as class 7). Simulated native share after the exclusion: `llamacpp.status.next.install` 11 of 11, `next.upgrade` 14 of 14, `engine.run.preview.undo_hint` 7 of 7, `write.set.held_alone` 17 of 23, `write.set.unaccept_alone` 12 of 12 (all above 30 percent): 5 false positives cleared. `setup.instr.choose_model` also clears the share (22 of 22) but is a real defect: `python scripts/translate.py models table` became `... models الجدول`, a translated subcommand, so the command no longer runs. Rule for this row: when the value holds the English command's prefix tokens and then non-Latin words where English holds Latin command tokens, replace that span by English's command run (language-free, `needs_review`). 1 row. `models.quality.row` ar (0 of 17 Arabic letters; labels left in English) is the same defect as the class 7 row and stays: 1.

Why safe: the exemption removes only tokens English also contains. Do not use Revert to English for these rows (finding 1). After applying: re-run the check; 5 findings disappear; `choose_model` shows the command identical to English.

## Totals

All counts are rows of the 245. "Auto-fixable by rule" changes the stored text. "Clearable as false positive" changes the checker, not the text. "Remaining" is Brief for AI Tool or Retranslate (Revert to English is the no-skill stopgap for placeholder and brand rows). A fix on one row can leave a sibling row of the same key open (`settings.setup.other` is a placeholder and a brand row; `after_run.result.code` also has 2 length rows that clear once the value equals English); each row is counted once and the sibling effect after fixing is unverified.

| Class | Rows | Auto-fixable by rule | Clearable as false positive | Remaining |
|---|---|---|---|---|
| parity.count extra placeholder | 23 | 14 | 0 | 9 |
| parity.count lost placeholder | 32 | 14 | 0 | 18 |
| dnt.count brand missing | 36 | 12 | 0 | 24 |
| markup domain span | 2 | 0 | 0 | 2 |
| label.infinitive | 50 | 15 | 21 | 14 |
| length.ratio | 27 | 0 | 17 | 10 |
| english.leftover / bracketed | 68 | 3 | 59 | 6 |
| script.wrong | 7 | 1 | 5 | 1 |
| **Total** | **245** | **59** | **102** | **84** |

Check: 23 + 32 + 36 + 2 + 50 + 27 + 68 + 7 = 245; 59 + 102 + 84 = 245. Rows needing a language table: 12 (dnt B1) + 15 (label F1, F2) = 25 of the 59 auto-fixes; the other 34 are language-free. All 59 auto-fixes carry `needs_review` until the real validators are run on them (unverified).

Unverified, all classes: the result of each rule through the real hub validators (none built or run), the grammar of every rewritten value, the readings of Arabic and French marked above, and whether the Fix button's `needs_review` list can carry 59 rows without noise.
