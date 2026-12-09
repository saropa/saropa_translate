1. better fixes needed

ref: 

D:\src\contacts\bugs\BUG_icu_plural_override_hi_bn.md

D:\src\contacts\bugs\BUG_untranslated_l10n_messages.md



2. audit mode does a necessary cleaning before commit is possible

ref: d:\src\contacts\scripts\l10n\setup_arb_translate.py
ref: bugs\better fixes needed.png


  Log saved: D:\src\contacts\reports\20261207\20261207_120756_arb_translate.log
  Missing-translations report: D:\src\contacts\reports\20261207\20261207_120756_l10n_missing_translations.json
  L10n failures report: D:\src\contacts\reports\20261207\20261207_120756_l10n_failures.json
  L10n ERRORS JSON:     D:\src\contacts\reports\20261207\20261207_120756_l10n_translation_errors.json


3. we need better CPU-based auditing after every GPU translation. we should translate into a holding area (database) and only if it passes do we migrate. 

ref: \bugs\qa_queue\contacts_mt_all_adjacent_word_repeat_loops.md
