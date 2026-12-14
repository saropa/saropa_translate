# Audit of the 59 automatic rule repairs on the real stored files

Scope: the repairs `translate.py repair d:\src\saropa_translate --preview --json` offers today (isolated settings folder; the preview wrote nothing and no repair was applied to any file). No model or translation ran. The preview offered 61 repairs when this audit was made (45 after the grammar guards, see Guards added; unverified by a new preview): the 59 rule repairs below and 2 `collapse_repeat` repairs that belong to another repair family and are not judged here.

## Method

Each row was judged by structural checks that need no language knowledge, against the English source and the old value:

1. Placeholders and brands: the multiset of placeholder and brand spans after the repair equals English's.
2. No new double space, edge space, doubled or stray punctuation, unbalanced bracket.
3. No truncated or invented word: every word after the repair occurs in the old value, the English or the rule tables.
4. Script: no letters of a script that neither the old value nor English uses.
5. Length after / before within 0.5x to 2x.
6. Colon count and sentence-mark count after equal English's or the old value's.
7. Span: the diff between old and new value (word pieces) is listed; rows with more than one edit or an edit over 3 words are flagged `wide`.

Grammar, agreement and idiom are NOT judged anywhere in this file: unverified.

## Result

- Rows: 59. Pass all checks: 51. Fail at least one check: 8.
- All 8 failures are the length check (8 rows): 4 one-word labels that must gain the lost placeholder (ratio 2.6 to 4.6) and 4 texts that must lose a `(... {code})` span or lead-in (ratio 0.27 to 0.49). In every one the whole difference is the targeted placeholder span (column Edit), so the failure is inherent to the repair and is not a defect; no length guard was added because it would refuse exactly the repairs the rules exist to make.
- Rows flagged `wide`: 6 (an edit over 3 words or more than one edit). They are the lead-in and parenthetical deletions of 4 repairs (`Aperçu avec {model} : `, `Code de sortie {code} : `, ` (code de sortie {code})`), the `Mise à jour de` phrase and the command-words rewrite (2 edits). Each equals what its rule states; none changes more than its span.
- No row failed placeholder, brand, double-space, stray-punctuation, truncation, script, colon or sentence checks. The new span guard (`hub/repair/span_guard.py`) accepts all 59.
- 6 rows come from `extension/l10n/bundle.l10n.fr.json` and `bundle.l10n.ar.json`, where the key is the English text; some repeat a keyed row's text and are counted separately, as the preview offers them.

## Table 1: before, after, English, verdict

Edit shows the removed (-) and inserted (+) pieces. Verdict: OK, or the failed check.

| # | Rule | Loc | File | Key | English | Before | After | Edit | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 1 | remove_extra_placeholder | ar | dashboard/strings/benchmark.ar.json | benchmark.trial.preview.summary | {ok} ready to use, {held} held back. Nothing has been written to the project. | معاينة باستخدام {model}: {ok} جاهز للاستخدام، {held} تم تأجيله. لم يتم كتابة أي شيء في المشروع. | {ok} جاهز للاستخدام، {held} تم تأجيله. لم يتم كتابة أي شيء في المشروع. | -'معاينة باستخدام {model}: ' +'' | OK |
| 2 | append_label_placeholder | ar | dashboard/strings/engines.ar.json | engines.action.download | Download {version} | تحميل | تحميل {version} | -'' +' {version}' | FAIL length 3.00 |
| 3 | append_label_placeholder | ar | dashboard/strings/engines.ar.json | engines.action.download_size | Download {version}, {size} | تحميل | تحميل {version}, {size} | -'' +' {version}, {size}' | FAIL length 4.60 |
| 4 | append_label_placeholder | ar | dashboard/strings/engines.ar.json | engines.action.license | Get License Text for {version} | احصل على نص الترخيص | احصل على نص الترخيص {version} | -'' +' {version}' | OK |
| 5 | restore_brand_term | ar | dashboard/strings/languages.ar.json | languages.git.history | Saropa Translate's record files are never committed by themselves. Translate > Commit lists them, unticked. | ملفات سجل الأداة لا تُرسل أبدًا بمفردها. ترجمة > قائمة الإرسال، غير مُعلّمة. | ملفات سجل Saropa Translate لا تُرسل أبدًا بمفردها. ترجمة > قائمة الإرسال، غير مُعلّمة. | -'الأداة' +'Saropa Translate' | OK |
| 6 | remove_extra_placeholder | ar | dashboard/strings/overview.ar.json | overview.manifest_text.show_all | Show all changed lines | أظهر جميع {count} الأسطر التي تم تغييرها | أظهر جميع الأسطر التي تم تغييرها | -' {count}' +'' | OK |
| 7 | append_label_placeholder | ar | dashboard/strings/overview.ar.json | overview.menu.export | Export {language} Report | تصدير التقرير | تصدير التقرير {language} | -'' +' {language}' | OK |
| 8 | append_label_placeholder | ar | dashboard/strings/overview.ar.json | overview.menu.review_waiting | Review Waiting {language} Texts | مراجعة النصوص قيد الانتظار | مراجعة النصوص قيد الانتظار {language} | -'' +' {language}' | OK |
| 9 | append_label_placeholder | ar | dashboard/strings/overview.ar.json | overview.menu.show_problems | Open Problems for {language} | المشاكل المفتوحة | المشاكل المفتوحة {language} | -'' +' {language}' | OK |
| 10 | restore_brand_term | ar | dashboard/strings/overview.ar.json | overview.save.read_only | Saropa Translate never changes this project, so these changes stay in Saropa Translate's settings copy and cannot be saved. | لا يغير Saropa Translate هذا المشروع أبدًا، لذا تظل هذه التغييرات في نسخة الأداة ولا يمكن حفظها. | لا يغير Saropa Translate هذا المشروع أبدًا، لذا تظل هذه التغييرات في نسخة Saropa Translate ولا يمكن حفظها. | -'الأداة' +'Saropa Translate' | OK |
| 11 | restore_brand_term | ar | dashboard/strings/problems.ar.json | problems.bar.copy | Saropa Translate keeps this until you save it to the project on Setup > Languages. | يحتفظ الأداة بهذا حتى يتم حفظه في المشروع. | يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع. | -'الأداة' +'Saropa Translate' | OK |
| 12 | append_label_placeholder | ar | dashboard/strings/problems.ar.json | problems.step.start | Start Step {step} | ابدأ | ابدأ {step} | -'' +' {step}' | FAIL length 2.75 |
| 13 | remove_extra_brand | ar | dashboard/strings/reports.ar.json | reports.unavailable.other | Something needed for checking is missing. The Translate screen shows how to fix it. | يحتاج شيءٌ Saropa إلى إصلاحه، ويوضح "نظرة عامة" كيفية معالجته. | يحتاج شيءٌ إلى إصلاحه، ويوضح "نظرة عامة" كيفية معالجته. | -' Saropa' +'' | OK |
| 14 | restore_brand_term | ar | dashboard/strings/review.ar.json | review.bar.copy | Saropa Translate keeps this until it is saved to the project. | يحتفظ الأداة بهذا حتى يتم حفظه في المشروع. | يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع. | -'الأداة' +'Saropa Translate' | OK |
| 15 | remove_extra_placeholder | ar | dashboard/strings/review.ar.json | review.generator | This project's own script can overwrite texts changed here. Turn that script off or move its output, or the texts are lost on its next run. Its files: | سيضع مولد المشروع الخاص به مرة أخرى الترجمات المحفوظة له: {files} | سيضع مولد المشروع الخاص به مرة أخرى الترجمات المحفوظة له: | -' {files}' +'' | OK |
| 16 | restore_brand_term | ar | dashboard/strings/review.ar.json | review.narrow.source.hub | Saropa Translate's records | سجلات الأداة الخاصة بها | سجلات Saropa Translate الخاصة بها | -'الأداة' +'Saropa Translate' | OK |
| 17 | remove_extra_placeholder | ar | dashboard/strings/translate.ar.json | translate.head.waiting.one | Texts are waiting to be translated | يُنتظر ترجمة {count} النص | يُنتظر ترجمة النص | -'{count} ' +'' | OK |
| 18 | remove_extra_placeholder | ar | dashboard/strings/translate.ar.json | translate.head.waiting.other | Texts are waiting to be translated | يُنتظر ترجمة {count} نصوص | يُنتظر ترجمة نصوص | -'{count} ' +'' | OK |
| 19 | remove_extra_placeholder | ar | scripts/.shared/hub/l10n/locales/ar/after_run.json | after_run.result.check_failed | Found problems. The step's log lists them. | تم العثور على مشاكل (رمز الخروج {code}) | تم العثور على مشاكل | -' (رمز الخروج {code})' +'' | FAIL length 0.49 |
| 20 | remove_extra_placeholder | ar | scripts/.shared/hub/l10n/locales/ar/after_run.json | after_run.result.code | {meaning} | رمز الخروج {code}: {meaning} | {meaning} | -'رمز الخروج {code}: ' +'' | FAIL length 0.32 |
| 21 | remove_english_gloss | ar | scripts/.shared/hub/l10n/locales/ar/mcp.json | mcp.prompt.triage_project.text | Triage the translations of project {project} with the Saropa Translate tools. Run audit_project, then list_findings for {project}. Group the findings by check id, explain each group with explain_check, and list what to fix first: hard findings before soft, the most strings first. Do not change anything yet. | قم بفرز ترجمات المشروع {project} باستخدام أدوات Saropa Translate. قم بتشغيل audit_project، ثم list_findings لـ {project}. قم بتجميع النتائج حسب معرف التحقق (check id)، وشرح كل مجموعة باستخدام explain_check، وقم بإعداد قائمة بالأولويات للإصلاح: النتائج الصعبة قبل الناعمة، والأكثر أهمية أولاً. لا تقم بأي تغييرات حتى الآن. | قم بفرز ترجمات المشروع {project} باستخدام أدوات Saropa Translate. قم بتشغيل audit_project، ثم list_findings لـ {project}. قم بتجميع النتائج حسب معرف التحقق، وشرح كل مجموعة باستخدام explain_check، وقم بإعداد قائمة بالأولويات للإصلاح: النتائج الصعبة قبل الناعمة، والأكثر أهمية أولاً. لا تقم بأي تغييرات حتى الآن. | -' (check id)' +'' | OK |
| 22 | restore_command_words | ar | scripts/.shared/hub/l10n/locales/ar/setup.json | setup.instr.choose_model | Choose a model: python scripts/translate.py models table, then python scripts/translate.py models choose. | اختر نموذجًا: python scripts/translate.py models الجدول، ثم python scripts/translate.py models اختر. | اختر نموذجًا: python scripts/translate.py models table، ثم python scripts/translate.py models choose. | -'الجدول' +'table'; -'اختر' +'choose' | OK [2 edits] |
| 23 | remove_english_gloss | ar | scripts/.shared/hub/l10n/locales/ar/write.json | write.undo.changed | Not undone: {files} changed after this run, and Undo never overwrites a later change. To change it now, run the action again or edit the file. | غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية "إلغاء" (Undo) بإعادة كتابة أي تغيير لاحق. لتغييره الآن، قم بتشغيل الإجراء مرة أخرى أو عدّل الملف. | غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية "إلغاء" بإعادة كتابة أي تغيير لاحق. لتغييره الآن، قم بتشغيل الإجراء مرة أخرى أو عدّل الملف. | -' (Undo)' +'' | OK |
| 24 | restore_label_infinitive | fr | dashboard/strings.fr.json | models.choose | Choose {tag} | Choisissez {tag} | Choisir {tag} | -'Choisissez' +'Choisir' | OK |
| 25 | remove_extra_placeholder | fr | dashboard/strings/benchmark.fr.json | benchmark.trial.preview.summary | {ok} ready to use, {held} held back. Nothing has been written to the project. | Aperçu avec {model} : {ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet. | {ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet. | -'Aperçu avec {model} : ' +'' | OK [wide (more than 3 words)] |
| 26 | append_label_placeholder | fr | dashboard/strings/engines.fr.json | engines.action.download | Download {version} | Télécharger | Télécharger {version} | -'' +' {version}' | OK |
| 27 | append_label_placeholder | fr | dashboard/strings/engines.fr.json | engines.action.download_size | Download {version}, {size} | Télécharger | Télécharger {version}, {size} | -'' +' {version}, {size}' | FAIL length 2.64 |
| 28 | append_label_placeholder | fr | dashboard/strings/engines.fr.json | engines.action.license | Get License Text for {version} | Obtenir le texte de la lic​ence | Obtenir le texte de la lic​ence {version} | -'' +' {version}' | OK |
| 29 | restore_label_infinitive | fr | dashboard/strings/engines.fr.json | engines.action.update_model | Update {version} | Mise à jour {version} | Mettre à jour {version} | -'Mise' +'Mettre' | OK |
| 30 | restore_label_infinitive | fr | dashboard/strings/engines.fr.json | engines.signin.update | Update Entry | Mise à jour de l'entrée | Mettre à jour l'entrée | -'Mise' +'Mettre'; -'de ' +'' | OK [2 edits] |
| 31 | restore_label_infinitive | fr | dashboard/strings/issues.fr.json | issues.dev.update.one | Update 1 Report | Mise à jour 1 Rapport | Mettre à jour 1 Rapport | -'Mise' +'Mettre' | OK |
| 32 | restore_label_infinitive | fr | dashboard/strings/kit.fr.json | kit.header.refresh | Check again now | Vérifiez à nouveau maintenant | Vérifier à nouveau maintenant | -'Vérifiez' +'Vérifier' | OK |
| 33 | restore_brand_term | fr | dashboard/strings/languages.fr.json | languages.git.history | Saropa Translate's record files are never committed by themselves. Translate > Commit lists them, unticked. | L'historique des fichiers de l'outil n'est jamais engagé par lui-même. Traduire > Engager les liste, non coché. | L'historique des fichiers de Saropa Translate n'est jamais engagé par lui-même. Traduire > Engager les liste, non coché. | -"l'outil" +'Saropa Translate' | OK |
| 34 | remove_extra_placeholder | fr | dashboard/strings/overview.fr.json | overview.manifest_text.show_all | Show all changed lines | Afficher les {count} lignes modifiées | Afficher les lignes modifiées | -'{count} ' +'' | OK |
| 35 | append_label_placeholder | fr | dashboard/strings/overview.fr.json | overview.menu.export | Export {language} Report | Exporter le rapport | Exporter le rapport {language} | -'' +' {language}' | OK |
| 36 | append_label_placeholder | fr | dashboard/strings/overview.fr.json | overview.menu.review_waiting | Review Waiting {language} Texts | Revue des textes en attente | Revue des textes en attente {language} | -'' +' {language}' | OK |
| 37 | append_label_placeholder | fr | dashboard/strings/overview.fr.json | overview.menu.show_problems | Open Problems for {language} | Problèmes Ouverts | Problèmes Ouverts {language} | -'' +' {language}' | OK |
| 38 | restore_brand_term | fr | dashboard/strings/overview.fr.json | overview.save.read_only | Saropa Translate never changes this project, so these changes stay in Saropa Translate's settings copy and cannot be saved. | Saropa Translate ne modifie jamais ce projet, donc ces modifications restent dans la copie de l'outil et ne peuvent pas être enregistrées. | Saropa Translate ne modifie jamais ce projet, donc ces modifications restent dans la copie de Saropa Translate et ne peuvent pas être enregistrées. | -"l'outil" +'Saropa Translate' | OK |
| 39 | restore_label_infinitive | fr | dashboard/strings/overview.fr.json | overview.settings.filter | Filter the list | Filtrez la liste | Filtrer la liste | -'Filtrez' +'Filtrer' | OK |
| 40 | restore_brand_term | fr | dashboard/strings/problems.fr.json | problems.bar.copy | Saropa Translate keeps this until you save it to the project on Setup > Languages. | L'outil conserve cela jusqu'à ce qu'il soit enregistré dans le projet. | Saropa Translate conserve cela jusqu'à ce qu'il soit enregistré dans le projet. | -"L'outil" +'Saropa Translate' | OK |
| 41 | restore_label_infinitive | fr | dashboard/strings/problems.fr.json | problems.keep.word | Keep "{word}" | Gardez "{word}" | Garder "{word}" | -'Gardez' +'Garder' | OK |
| 42 | append_label_placeholder | fr | dashboard/strings/problems.fr.json | problems.step.start | Start Step {step} | Commencer | Commencer {step} | -'' +' {step}' | OK |
| 43 | remove_extra_brand | fr | dashboard/strings/reports.fr.json | reports.unavailable.other | Something needed for checking is missing. The Translate screen shows how to fix it. | Quelque chose Saropa manque. L'aperçu montre comment le réparer. | Quelque chose manque. L'aperçu montre comment le réparer. | -' Saropa' +'' | OK |
| 44 | restore_brand_term | fr | dashboard/strings/review.fr.json | review.bar.copy | Saropa Translate keeps this until it is saved to the project. | L'outil conserve cela jusqu'à ce qu'il soit enregistré dans le projet. | Saropa Translate conserve cela jusqu'à ce qu'il soit enregistré dans le projet. | -"L'outil" +'Saropa Translate' | OK |
| 45 | restore_label_infinitive | fr | dashboard/strings/review.fr.json | review.bulk.keep.one | Keep {count} Text | Gardez {count} | Garder {count} | -'Gardez' +'Garder' | OK |
| 46 | restore_label_infinitive | fr | dashboard/strings/review.fr.json | review.bulk.keep.other | Keep {count} Texts | Gardez {count} | Garder {count} | -'Gardez' +'Garder' | OK |
| 47 | remove_extra_placeholder | fr | dashboard/strings/review.fr.json | review.generator | This project's own script can overwrite texts changed here. Turn that script off or move its output, or the texts are lost on its next run. Its files: | Le générateur propre à ce projet rétablirait ses traductions sauvegardées : {files} | Le générateur propre à ce projet rétablirait ses traductions sauvegardées : | -' {files}' +'' | OK |
| 48 | restore_brand_term | fr | dashboard/strings/review.fr.json | review.narrow.source.hub | Saropa Translate's records | Les propres enregistrements de l'outil | Les propres enregistrements de Saropa Translate | -"l'outil" +'Saropa Translate' | OK |
| 49 | restore_label_infinitive | fr | dashboard/strings/review.fr.json | review.primary.unlock.other | Unlock {count} Texts | Débloquez {count} textes | Débloquer {count} textes | -'Débloquez' +'Débloquer' | OK |
| 50 | remove_extra_placeholder | fr | dashboard/strings/translate.fr.json | translate.head.waiting.one | Texts are waiting to be translated | {count} le texte est en attente d'être traduit | Le texte est en attente d'être traduit | -'{count} le' +'Le' | OK |
| 51 | remove_extra_placeholder | fr | dashboard/strings/translate.fr.json | translate.head.waiting.other | Texts are waiting to be translated | {count} textes sont en attente de traduction | Textes sont en attente de traduction | -'{count} textes' +'Textes' | OK |
| 52 | restore_label_infinitive | fr | extension/l10n/bundle.l10n.fr.json | Check the engine | Check the engine | Vérifiez le moteur | Vérifier le moteur | -'Vérifiez' +'Vérifier' | OK |
| 53 | restore_label_infinitive | fr | extension/l10n/bundle.l10n.fr.json | Try {version} | Try {version} | Essayez {version} | Essayer {version} | -'Essayez' +'Essayer' | OK |
| 54 | restore_label_infinitive | fr | extension/l10n/bundle.l10n.fr.json | Unlock {count} Texts | Unlock {count} Texts | Débloquez {count} textes | Débloquer {count} textes | -'Débloquez' +'Débloquer' | OK |
| 55 | restore_label_infinitive | fr | extension/l10n/bundle.l10n.fr.json | Update 1 Report | Update 1 Report | Mise à jour 1 Rapport | Mettre à jour 1 Rapport | -'Mise' +'Mettre' | OK |
| 56 | restore_label_infinitive | fr | extension/l10n/bundle.l10n.fr.json | Update Entry | Update Entry | Mise à jour de l'entrée | Mettre à jour l'entrée | -'Mise' +'Mettre'; -'de ' +'' | OK [2 edits] |
| 57 | remove_extra_placeholder | fr | scripts/.shared/hub/l10n/locales/fr/after_run.json | after_run.result.check_failed | Found problems. The step's log lists them. | Problèmes trouvés (code de sortie {code}) | Problèmes trouvés | -' (code de sortie {code})' +'' | FAIL length 0.41 [wide (more than 3 words)] |
| 58 | remove_extra_placeholder | fr | scripts/.shared/hub/l10n/locales/fr/after_run.json | after_run.result.code | {meaning} | Code de sortie {code} : {meaning} | {meaning} | -'Code de sortie {code} : ' +'' | FAIL length 0.27 [wide (more than 3 words)] |
| 59 | restore_code_name | fr | scripts/.shared/hub/l10n/locales/fr/engines.json | engines.opt.registry | model registry JSON (default: the tracked model_registry.json) | registre de modèles JSON (par défaut : le modèle_tracked_model_registry.json) | registre de modèles JSON (par défaut : le model_registry.json) | -'modèle_tracked_model_registry' +'model_registry' | OK |

## Table 2: rows to glance at by a reader of French or Arabic

Grammar is unverified: no judgment is made here. These rows put new wording into a value (an infinitive, a brand in a sentence, an appended token without a connector, a count removed from a sentence) or delete a word a reader may want. Every row is already `needs_review` in the preview. Left out: the 4 rows whose result equals the removal of a `({code})` span or whose result is the English text itself (`after_run.result.check_failed` and `after_run.result.code`, both languages).

| Loc | File | Key | Before | After |
|---|---|---|---|---|
| ar | dashboard/strings/benchmark.ar.json | benchmark.trial.preview.summary | معاينة باستخدام {model}: {ok} جاهز للاستخدام، {held} تم تأجيله. لم يتم كتابة أي شيء في المشروع. | {ok} جاهز للاستخدام، {held} تم تأجيله. لم يتم كتابة أي شيء في المشروع. |
| ar | dashboard/strings/engines.ar.json | engines.action.download | تحميل | تحميل {version} |
| ar | dashboard/strings/engines.ar.json | engines.action.download_size | تحميل | تحميل {version}, {size} |
| ar | dashboard/strings/engines.ar.json | engines.action.license | احصل على نص الترخيص | احصل على نص الترخيص {version} |
| ar | dashboard/strings/languages.ar.json | languages.git.history | ملفات سجل الأداة لا تُرسل أبدًا بمفردها. ترجمة > قائمة الإرسال، غير مُعلّمة. | ملفات سجل Saropa Translate لا تُرسل أبدًا بمفردها. ترجمة > قائمة الإرسال، غير مُعلّمة. |
| ar | dashboard/strings/overview.ar.json | overview.manifest_text.show_all | أظهر جميع {count} الأسطر التي تم تغييرها | أظهر جميع الأسطر التي تم تغييرها |
| ar | dashboard/strings/overview.ar.json | overview.menu.export | تصدير التقرير | تصدير التقرير {language} |
| ar | dashboard/strings/overview.ar.json | overview.menu.review_waiting | مراجعة النصوص قيد الانتظار | مراجعة النصوص قيد الانتظار {language} |
| ar | dashboard/strings/overview.ar.json | overview.menu.show_problems | المشاكل المفتوحة | المشاكل المفتوحة {language} |
| ar | dashboard/strings/overview.ar.json | overview.save.read_only | لا يغير Saropa Translate هذا المشروع أبدًا، لذا تظل هذه التغييرات في نسخة الأداة ولا يمكن حفظها. | لا يغير Saropa Translate هذا المشروع أبدًا، لذا تظل هذه التغييرات في نسخة Saropa Translate ولا يمكن حفظها. |
| ar | dashboard/strings/problems.ar.json | problems.bar.copy | يحتفظ الأداة بهذا حتى يتم حفظه في المشروع. | يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع. |
| ar | dashboard/strings/problems.ar.json | problems.step.start | ابدأ | ابدأ {step} |
| ar | dashboard/strings/reports.ar.json | reports.unavailable.other | يحتاج شيءٌ Saropa إلى إصلاحه، ويوضح "نظرة عامة" كيفية معالجته. | يحتاج شيءٌ إلى إصلاحه، ويوضح "نظرة عامة" كيفية معالجته. |
| ar | dashboard/strings/review.ar.json | review.bar.copy | يحتفظ الأداة بهذا حتى يتم حفظه في المشروع. | يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع. |
| ar | dashboard/strings/review.ar.json | review.generator | سيضع مولد المشروع الخاص به مرة أخرى الترجمات المحفوظة له: {files} | سيضع مولد المشروع الخاص به مرة أخرى الترجمات المحفوظة له: |
| ar | dashboard/strings/review.ar.json | review.narrow.source.hub | سجلات الأداة الخاصة بها | سجلات Saropa Translate الخاصة بها |
| ar | dashboard/strings/translate.ar.json | translate.head.waiting.one | يُنتظر ترجمة {count} النص | يُنتظر ترجمة النص |
| ar | dashboard/strings/translate.ar.json | translate.head.waiting.other | يُنتظر ترجمة {count} نصوص | يُنتظر ترجمة نصوص |
| ar | scripts/.shared/hub/l10n/locales/ar/mcp.json | mcp.prompt.triage_project.text | قم بفرز ترجمات المشروع {project} باستخدام أدوات Saropa Translate. قم بتشغيل audit_project، ثم list_findings لـ {project}. قم بتجميع النتائج حسب معرف التحقق (check id)، وشرح كل مجموعة باستخدام explain_check، وقم بإعداد قائمة بالأولويات للإصلاح: النتائج الصعبة قبل الناعمة، والأكثر أهمية أولاً. لا تقم بأي تغييرات حتى الآن. | قم بفرز ترجمات المشروع {project} باستخدام أدوات Saropa Translate. قم بتشغيل audit_project، ثم list_findings لـ {project}. قم بتجميع النتائج حسب معرف التحقق، وشرح كل مجموعة باستخدام explain_check، وقم بإعداد قائمة بالأولويات للإصلاح: النتائج الصعبة قبل الناعمة، والأكثر أهمية أولاً. لا تقم بأي تغييرات حتى الآن. |
| ar | scripts/.shared/hub/l10n/locales/ar/setup.json | setup.instr.choose_model | اختر نموذجًا: python scripts/translate.py models الجدول، ثم python scripts/translate.py models اختر. | اختر نموذجًا: python scripts/translate.py models table، ثم python scripts/translate.py models choose. |
| ar | scripts/.shared/hub/l10n/locales/ar/write.json | write.undo.changed | غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية "إلغاء" (Undo) بإعادة كتابة أي تغيير لاحق. لتغييره الآن، قم بتشغيل الإجراء مرة أخرى أو عدّل الملف. | غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية "إلغاء" بإعادة كتابة أي تغيير لاحق. لتغييره الآن، قم بتشغيل الإجراء مرة أخرى أو عدّل الملف. |
| fr | dashboard/strings.fr.json | models.choose | Choisissez {tag} | Choisir {tag} |
| fr | dashboard/strings/benchmark.fr.json | benchmark.trial.preview.summary | Aperçu avec {model} : {ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet. | {ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet. |
| fr | dashboard/strings/engines.fr.json | engines.action.download | Télécharger | Télécharger {version} |
| fr | dashboard/strings/engines.fr.json | engines.action.download_size | Télécharger | Télécharger {version}, {size} |
| fr | dashboard/strings/engines.fr.json | engines.action.license | Obtenir le texte de la lic​ence | Obtenir le texte de la lic​ence {version} |
| fr | dashboard/strings/engines.fr.json | engines.action.update_model | Mise à jour {version} | Mettre à jour {version} |
| fr | dashboard/strings/engines.fr.json | engines.signin.update | Mise à jour de l'entrée | Mettre à jour l'entrée |
| fr | dashboard/strings/issues.fr.json | issues.dev.update.one | Mise à jour 1 Rapport | Mettre à jour 1 Rapport |
| fr | dashboard/strings/kit.fr.json | kit.header.refresh | Vérifiez à nouveau maintenant | Vérifier à nouveau maintenant |
| fr | dashboard/strings/languages.fr.json | languages.git.history | L'historique des fichiers de l'outil n'est jamais engagé par lui-même. Traduire > Engager les liste, non coché. | L'historique des fichiers de Saropa Translate n'est jamais engagé par lui-même. Traduire > Engager les liste, non coché. |
| fr | dashboard/strings/overview.fr.json | overview.manifest_text.show_all | Afficher les {count} lignes modifiées | Afficher les lignes modifiées |
| fr | dashboard/strings/overview.fr.json | overview.menu.export | Exporter le rapport | Exporter le rapport {language} |
| fr | dashboard/strings/overview.fr.json | overview.menu.review_waiting | Revue des textes en attente | Revue des textes en attente {language} |
| fr | dashboard/strings/overview.fr.json | overview.menu.show_problems | Problèmes Ouverts | Problèmes Ouverts {language} |
| fr | dashboard/strings/overview.fr.json | overview.save.read_only | Saropa Translate ne modifie jamais ce projet, donc ces modifications restent dans la copie de l'outil et ne peuvent pas être enregistrées. | Saropa Translate ne modifie jamais ce projet, donc ces modifications restent dans la copie de Saropa Translate et ne peuvent pas être enregistrées. |
| fr | dashboard/strings/overview.fr.json | overview.settings.filter | Filtrez la liste | Filtrer la liste |
| fr | dashboard/strings/problems.fr.json | problems.bar.copy | L'outil conserve cela jusqu'à ce qu'il soit enregistré dans le projet. | Saropa Translate conserve cela jusqu'à ce qu'il soit enregistré dans le projet. |
| fr | dashboard/strings/problems.fr.json | problems.keep.word | Gardez "{word}" | Garder "{word}" |
| fr | dashboard/strings/problems.fr.json | problems.step.start | Commencer | Commencer {step} |
| fr | dashboard/strings/reports.fr.json | reports.unavailable.other | Quelque chose Saropa manque. L'aperçu montre comment le réparer. | Quelque chose manque. L'aperçu montre comment le réparer. |
| fr | dashboard/strings/review.fr.json | review.bar.copy | L'outil conserve cela jusqu'à ce qu'il soit enregistré dans le projet. | Saropa Translate conserve cela jusqu'à ce qu'il soit enregistré dans le projet. |
| fr | dashboard/strings/review.fr.json | review.bulk.keep.one | Gardez {count} | Garder {count} |
| fr | dashboard/strings/review.fr.json | review.bulk.keep.other | Gardez {count} | Garder {count} |
| fr | dashboard/strings/review.fr.json | review.generator | Le générateur propre à ce projet rétablirait ses traductions sauvegardées : {files} | Le générateur propre à ce projet rétablirait ses traductions sauvegardées : |
| fr | dashboard/strings/review.fr.json | review.narrow.source.hub | Les propres enregistrements de l'outil | Les propres enregistrements de Saropa Translate |
| fr | dashboard/strings/review.fr.json | review.primary.unlock.other | Débloquez {count} textes | Débloquer {count} textes |
| fr | dashboard/strings/translate.fr.json | translate.head.waiting.one | {count} le texte est en attente d'être traduit | Le texte est en attente d'être traduit |
| fr | dashboard/strings/translate.fr.json | translate.head.waiting.other | {count} textes sont en attente de traduction | Textes sont en attente de traduction |
| fr | extension/l10n/bundle.l10n.fr.json | Check the engine | Vérifiez le moteur | Vérifier le moteur |
| fr | extension/l10n/bundle.l10n.fr.json | Try {version} | Essayez {version} | Essayer {version} |
| fr | extension/l10n/bundle.l10n.fr.json | Unlock {count} Texts | Débloquez {count} textes | Débloquer {count} textes |
| fr | extension/l10n/bundle.l10n.fr.json | Update 1 Report | Mise à jour 1 Rapport | Mettre à jour 1 Rapport |
| fr | extension/l10n/bundle.l10n.fr.json | Update Entry | Mise à jour de l'entrée | Mettre à jour l'entrée |
| fr | scripts/.shared/hub/l10n/locales/fr/engines.json | engines.opt.registry | registre de modèles JSON (par défaut : le modèle_tracked_model_registry.json) | registre de modèles JSON (par défaut : le model_registry.json) |

Rows listed: 55.

## Guards added

- `hub/repair/span_guard.py`, called from `engine.candidate` for every rule repair (preview and apply both): refuses with `repair.skip.span_exceeded` when the diff between old and new value is not the shape the rule states (one deletion holding the extra placeholder plus at most a capital letter; text appended at the end made of placeholders and punctuation only; one table noun replaced by an English brand; one deleted brand; edits inside the leading verb only; deleted bracketed English words only; damaged code names and translated command words replaced from the English) or when it has more edits than the rule makes.
- Same call: structure checks (no new double space, edge space, doubled or stray punctuation, unbalanced bracket, new script, truncated or invented word). They run on the repaired value alone against the old value and the English.
- Real-value tests: `SpanGuardTests` in `scripts/.shared/hub/tests/test_repair_rules.py`.

- Grammar guards (`rule_common.sentence_count`, `opens_sentence`; `placeholder_extra_fix`, `brand_fix`, `label_tail_fix`): 16 of the 59 repairs listed above are now refused (rows 5, 9, 11, 12, 13, 15, 19, 33, 37, 40, 42, 43, 47, 50, 51, 57 of `rule_repair_grammar_check.md`, numbered as in its own table). 43 rule repairs remain; with the 2 `collapse_repeat` repairs the preview offers 45. Tests: `GrammarGuardTests` in `scripts/.shared/hub/tests/test_repair_rules.py`.

## Unverified

- Grammar, agreement, article and preposition use of every rewritten value, in French and Arabic. In particular: the 4 appended-token rows whose English has a connector the rule cannot supply (`Get License Text for {version}`, `Open Problems for {language}`: no `de`/`pour`/`لـ`), `translate.head.waiting.other` fr (`Textes sont en attente de traduction` has no article), and the 2 `remove_english_gloss` rows (whether `(Undo)` and `(check id)` are literal names a reader looks for).
- Whether the stored values were correct before the repair; only the change is audited.
