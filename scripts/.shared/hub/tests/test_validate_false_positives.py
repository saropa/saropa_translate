"""Checker false positives of the 245-row analysis (docs/analysis/more_auto_fixes.md classes 5 to 8).

Each rule has a negative test (the real value from bugs/lints.json is no longer flagged) and a positive test
(a truly wrong value of the same shape is still flagged), so a rule cannot grow into hiding a defect.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.spans import brand_list  # noqa: E402
from hub.validate import ValidateContext, memo, validate  # noqa: E402


def ids(english, value, locale):
    """The check ids raised for one value."""
    return {f.check_id for f in validate(english, value, ValidateContext(locale, "generic"))}


class LengthRatioTests(unittest.TestCase):
    """The ratio is taken against at least 12 characters of English."""

    def test_short_english_that_grows_is_not_flagged(self):
        """Real rows: 'In use' to 22 characters, 'Saving...' to 26."""
        self.assertNotIn("length.ratio", ids("In use", "En cours d'utilisation", "fr"))
        self.assertNotIn("length.ratio", ids("Saving…", "Enregistrement en cours...", "fr"))

    def test_real_blowup_and_shrink_still_flagged(self):
        """A value over 36 characters for short English, and a value far shorter than English, still trip."""
        self.assertIn("length.ratio", ids("In use", "x" * 40, "fr"))
        self.assertIn("length.ratio", ids("A long English sentence that explains the whole situation to a reader.",
                                          "Court texte ici ok", "fr"))

    def test_abbreviation_mistranslation_is_still_flagged(self):
        """A 3 to 4 letter capital abbreviation that became a long phrase stays visible."""
        self.assertIn("length.ratio", ids("NAS", "نظام التخزين المتصل بالشبكة", "ar"))

    def test_two_letter_english_is_not_judged(self):
        """Acronyms of two letters ('FS', 'AI') are skipped: the ratio is noise at that length."""
        self.assertNotIn("length.ratio", ids("FS", "النظام المالي", "ar"))
        self.assertNotIn("length.ratio", ids("AI", "الذكاء الاصطناعي المتقدم", "ar"))

    def test_truncation_ratio_is_still_flagged(self):
        """A value at about a fifth of the English length (real 0.18-0.27 rows) still trips."""
        self.assertIn("length.ratio", ids("Choose the settings file that you want to open right now, please", "اختر ملف الإعدادات", "ar"))


class AdjacentSeparatorTests(unittest.TestCase):
    """loop.adjacent / loop.echo: a separator or a repeated English 'one' excuses a repeated word."""

    def test_label_colon_word_is_not_a_stutter(self):
        """Real Arabic rows levels.applied and engines.opt.old: 'X: X ...' is label and phrase."""
        for english, value in (("Applied: changed", "تم: تم تغيير"),
                               ("Default: current default", "الافتراضي: الافتراضي الحالي")):
            found = ids(english, value, "ar")
            self.assertNotIn("loop.adjacent", found, value)
            self.assertNotIn("loop.echo", found, value)

    def test_number_word_repeated_with_english_one_twice(self):
        """English 'one by one, one only' repeats 'one', so 'واحدة واحدة' is faithful."""
        found = ids("one by one, one only", "واحدة واحدة", "ar")
        self.assertNotIn("loop.adjacent", found)
        self.assertNotIn("loop.echo", found)

    def test_real_stutters_are_still_flagged(self):
        """No separator and no English repeat: still a loop finding."""
        for english, value in (("Previous reset", "إعادة سابقة سابقة"), ("Setting", "إعداد إعداد")):
            found = ids(english, value, "ar")
            self.assertTrue({"loop.adjacent", "loop.echo"} & found, value)

    def test_pair_alone_with_separator_is_still_flagged(self):
        """'X: X' with no other text has nothing to excuse it: still an echo."""
        self.assertIn("loop.echo", ids("Setting", "إعداد: إعداد", "ar"))

    def test_number_word_without_english_repeat_is_flagged(self):
        """The number-word excuse needs 'one' twice in the English."""
        found = ids("one only", "واحدة واحدة", "ar")
        self.assertTrue({"loop.adjacent", "loop.echo"} & found)


class LabelInfinitiveTests(unittest.TestCase):
    """Status and noun-phrase labels are not buttons."""

    def test_status_and_noun_labels_are_not_flagged(self):
        """Real French rows: participle, since/by/from/only and head-noun endings."""
        for english, value in (("Check failed", "Vérification échouée"), ("Open since {time}", "Ouvert depuis {time}"),
                               ("Test Only", "Test uniquement"), ("Test date", "Date du test"),
                               ("Install log: {path}", "Journal d'installation : {path}"),
                               ("Run refused: {error}", "Exécution refusée : {error}"),
                               ("Change History", "Historique des modifications")):
            self.assertNotIn("label.infinitive", ids(english, value, "fr"), english)

    def test_real_button_without_infinitive_is_still_flagged(self):
        """An imperative button label stays reported; so does a verb ending in -eed."""
        self.assertIn("label.infinitive", ids("Keep {count}", "Gardez {count}", "fr"))
        self.assertIn("label.infinitive", ids("Check the engine", "Vérifiez le moteur", "fr"))
        self.assertIn("label.infinitive", ids("Update speed", "Vitesse mise", "fr"))

    def test_verb_plus_noun_buttons_are_flagged(self):
        """Fix: a head noun alone no longer exempts; "Show log", "View history", "Export log" are buttons."""
        for english, value in (("Show log", "Journal affiché"), ("View history", "Historique visible"),
                               ("Export log", "Journal exporté"), ("Show preview", "Aperçu direct")):
            self.assertIn("label.infinitive", ids(english, value, "fr"), english)

    def test_captions_and_modifier_nouns_stay_exempt(self):
        """Real rows still cleared: a caption with data, a key name, and a noun phrase led by a modifier noun."""
        for english, value in (("Install log: {path}", "Journal d'installation : {path}"),
                               ("Delete Key", "Touche Suppr"), ("Change History", "Historique des modifications"),
                               ("Import preview", "Aperçu de l'importation")):
            self.assertNotIn("label.infinitive", ids(english, value, "fr"), english)


class EnglishLeftoverTests(unittest.TestCase):
    """Code, flags, commands and kept terms are not English left untranslated."""

    def test_commands_flags_and_terms_are_not_flagged(self):
        """Real rows: a flag list, a translate.py command, a launchctl command, a Qwen label."""
        cases = (
            ("--unaccept-finding takes no value, --remove or --accept-finding.",
             "--unaccept-finding ne prend aucune valeur, --remove ou --accept-finding.", "fr"),
            ("Next: install llama.cpp (translate.py llamacpp install).",
             "Suivant : installez llama.cpp (translate.py llamacpp install).", "fr"),
            ("Run in Terminal: launchctl setenv {name} \"{value}\"",
             "Exécuter dans le terminal : launchctl setenv {name} \"{value}\"", "fr"),
            ("Run: ollama pull {tag} (download: {size}).", "Exécuter : ollama pull {tag} (téléchargement : {size}).", "fr"),
            ("Service {name}: change it in Services (services.msc).",
             "Service {name} : modifiez-le dans Services (services.msc).", "fr"),
            ("Old pipeline skips Qwen", "Ancien pipeline saute Qwen", "fr"),
            ("README progress table", "Table de progression README", "fr"),
            ("Last edited in the Claude Code session \"{title}\" ({resume}).",
             "Dernière modification dans la session Claude Code «{title}» ({resume}).", "fr"),
        )
        for english, value, locale in cases:
            self.assertNotIn("english.leftover", ids(english, value, locale), english)

    def test_accented_word_is_not_the_english_word(self):
        """'unité' was read as the English word 'unit'; 'code' alone is one kept word of three."""
        self.assertNotIn("english.leftover", ids("A unit, code or symbol", "Une unité, un code ou un symbole", "fr"))

    def test_untranslated_english_is_still_flagged(self):
        """Plain English words kept, a mangled file name and a mangled command stay flagged."""
        self.assertIn("english.leftover", ids("Choose the settings file to open", "Choose the settings file to open", "fr"))
        # The file name was rewritten with extra letters stuck on: judged in full, still flagged.
        self.assertIn("english.leftover", ids("model registry JSON (default: the tracked model_registry.json)",
                                              "registre de modèles JSON (par défaut : le modèle_tracked_model_registry.json)", "fr"))
        # Labels left English in a log line: no command, no code, so nothing is exempt.
        self.assertIn("english.leftover", ids("[{source}] {test} {date} {tag} locale {locale}: {metric} {figure}{approx}; domain: {domain}; judge: {judge}",
                                              "[{source}] {test} {date} {tag} locale {locale}: {metric} {figure}{approx}؛ domain: {domain}؛ judge: {judge}", "ar"))

    def test_kept_terms_are_in_the_shared_brand_list(self):
        """The term list is the brand list's own kept scope, not a second list in the checker."""
        for term in ("Python", "Qwen", "NLLB", "Homebrew", "Claude Code", "JSON", "HTML", "README", "llama"):
            self.assertIn(term, brand_list.shipped(brand_list.SCOPE_KEPT))

    def test_bracketed_setting_name_is_not_flagged(self):
        """'(cwd)' is the setting name English holds; '(Undo)' is a real gloss and stays flagged."""
        ar_no_folder = "لم يتم البدء: مجلد العمل {folder} غير موجود في المشروع. قم بإنشائه، أو غير (cwd) في إعدادات الخطوة."
        english = "Did not start: the working folder {folder} is not in the project. Create it, or change cwd in the step's settings."
        self.assertNotIn("english.bracketed", ids(english, ar_no_folder, "ar"))
        self.assertIn("english.bracketed", ids("Undo never overwrites a later change.",
                                               "لا تقوم عملية \"إلغاء\" (Undo) بإعادة كتابة تغيير لاحق.", "ar"))


class ScriptWrongTests(unittest.TestCase):
    """Latin command text inside an Arabic value is not the wrong script."""

    AR_HELD = ("--accept-held لا يقبل قيمة، و--remove أو --accept-finding أو --unaccept-finding أو --keep-as-is.")
    EN_HELD = "--accept-held takes no value, --remove, --accept-finding, --unaccept-finding or --keep-as-is."

    def test_flags_are_not_counted(self):
        """Real rows: write.set.held_alone and write.set.unaccept_alone."""
        self.assertNotIn("script.wrong", ids(self.EN_HELD, self.AR_HELD, "ar"))
        self.assertNotIn("script.wrong", ids("--unaccept-finding takes no value, --remove or --accept-finding.",
                                             "--unaccept-finding لا يقبل قيمة، --remove أو --accept-finding.", "ar"))
        self.assertNotIn("script.wrong", ids("Next: install llama.cpp (translate.py llamacpp install).",
                                             "التالي: تثبيت llama.cpp (translate.py llamacpp install).", "ar"))

    def test_translated_subcommand_is_still_flagged(self):
        """setup.instr.choose_model: 'models table' became 'models <Arabic>', so the command no longer runs."""
        english = "Choose a model: python scripts/translate.py models table, then python scripts/translate.py models choose."
        value = "اختر نموذجًا: python scripts/translate.py models الجدول، ثم python scripts/translate.py models اختر."
        self.assertIn("script.wrong", ids(english, value, "ar"))

    def test_value_that_is_all_english_is_still_flagged(self):
        """A value with no Arabic at all stays wrong script."""
        self.assertIn("script.wrong", ids("Settings were saved for this project.", "Settings were saved for this project.", "ar"))


class AuditGuardTests(unittest.TestCase):
    """Guards from docs/analysis/checker_exemptions_audit.md: real defects the exemptions had hidden.

    Every value below is a stored translation of a registered project (saropa_lints, saropa_drift_advisor).
    """

    def test_english_function_word_beside_native_text_is_flagged(self):
        """ja compat.card.routes.dependency: the English 'in' stayed; only pubspec.yaml was blanked, so it vanished."""
        self.assertIn("english.leftover", ids("Dependency in pubspec.yaml", "依存関係 in pubspec.yaml", "ja"))

    def test_correct_translation_around_a_file_name_is_not_flagged(self):
        """The same shape translated fully (bn, ko real rows) stays clean."""
        self.assertNotIn("english.leftover", ids("{pubspec} in pubspec.yaml and {plugin} in analysis_options.yaml",
                                                 "pubspec.yaml-এ {pubspec} এবং analysis_options.yaml-এ {plugin}", "bn"))
        self.assertNotIn("english.leftover", ids("Removed exclusion pattern from analysis_options.yaml",
                                                 "analysis_options.yaml에서 제외 패턴 제거", "ko"))

    def test_english_glued_to_native_letters_is_flagged(self):
        """ru drift row: 'Cascade Delete' kept and glued to the Russian word; the Unicode word pattern fused them."""
        self.assertIn("english.leftover", ids("Cascade Delete Impact", "ВлияниеCascade Delete", "ru"))
        self.assertIn("english.leftover", ids("Drift debug server disconnected", "Drift debug serverが切断されました", "ja"))

    def test_english_phrase_repeated_before_the_translation_is_flagged(self):
        """ru saropa-log-capture row: 'Log Tags' repeated verbatim in front of the Russian."""
        self.assertIn("english.leftover", ids("Log Tags", "Log Tags Теги: Запись в журнале", "ru"))

    def test_translated_slash_alternative_is_not_shrunk_out_of_the_english(self):
        """ko row: 'show/hide' was blanked from the English only, which pushed a correct Korean text over the share."""
        english = "TODO / FIXME / HACK / XXX / BUG / KLUDGE / WORKAROUND — click to show/hide code markers"
        value = "TODO / FIXME / HACK / XXX / BUG / KLUDGE / WORKAROUND — 코드 마커를 표시하거나 숨기려면 클릭하세요."
        self.assertNotIn("english.leftover", ids(english, value, "ko"))

    def test_original_name_gloss_in_brackets_is_not_a_repeat(self):
        """Real contacts rows: a place or unit name glossed in brackets is a deliberate note, not English left over."""
        self.assertNotIn("english.leftover", ids("Sugar Cubes", "চিনির কিউবস (Sugar Cubes)", "bn"))
        self.assertNotIn("english.leftover", ids("Fort St. Elmo", "قلعه سنت المو (Fort St. Elmo)", "fa"))
        # The same English appended after the translation, outside brackets, is the defect.
        self.assertIn("english.leftover", ids("Quick Save", "빠른 저장 Quick Save", "ko"))

    def test_latin_languages_are_not_judged_for_function_words(self):
        """French and Spanish legitimately share short words such as 'a' or 'no'; only native-script locales are judged."""
        self.assertNotIn("english.leftover", ids("Dependency in pubspec.yaml", "Dépendance dans pubspec.yaml", "fr"))
        self.assertNotIn("english.leftover", ids("No pubspec.yaml found", "No se encontró pubspec.yaml", "es"))


class MemoKeyTests(unittest.TestCase):
    """Stored verdicts are keyed by the validator code and the brand list, so a rule change empties them."""

    def test_fingerprint_covers_the_new_module(self):
        """latin_text.py sits in validate/, which the fingerprint reads, and the kept scope is read by it too."""
        names = {p.name for p in memo._fingerprint_files()}
        self.assertIn("latin_text.py", names)
        self.assertIn("brand_list.py", names)


if __name__ == "__main__":
    unittest.main()
