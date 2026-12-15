"""The rule repairs of the fixability analysis (``docs/analysis/more_auto_fixes.md``), on the real stored values.

Why: 59 of the 245 problems that had no correcting button are fixable by fixed rules. Each rule is pinned on the
real English and translated texts the analysis read (Arabic and French from this tool's own files), with the
ambiguous neighbors that must stay untouched. Every result goes through ``engine.candidate``, which re-validates
it, so a rule that would leave a finding behind is shown refusing. The end-to-end cases run on a temp project
only; no real project file is read or written and no model runs.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import repair as repair_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.repair import engine, fixes, kinds, placeholder_extra_fix, rule_common, span_guard  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.validate import HARD, ValidateContext, validate  # noqa: E402

# The brand terms of the tool's own project config (``dnt_terms``), as the validator sees them.
BRANDS = ("Saropa Translate", "VS Code", "Ollama")


def rows_for(english: str, value: str, locale: str, dnt=BRANDS) -> list[engine.Row]:
    """The rows ``engine._rows`` would build for one value (hard findings and the rule soft ones), without files."""
    ctx = ValidateContext(locale=locale, profile="generic", dnt_terms=dnt)
    grouped: dict[str, list] = {}
    for item in validate(english, value, ctx):
        grouped.setdefault(kinds.kind_of(item), []).append(item)
    out = []
    for kind, found in grouped.items():
        if not any(f.severity == HARD for f in found) and not any(f.check_id in engine.RULE_SOFT_CHECKS for f in found):
            continue
        entry = SimpleNamespace(english=english, value=value, key="k")
        out.append(engine.Row("p-0000000000000000", kind, frozenset(f.check_id for f in found), None, entry, None, ctx))
    return out


def repair(english: str, value: str, locale: str, kind: str | None = None) -> fixes.Fix:
    """The re-validated repair of the one row of *kind* (or the only row); raises NoFix like the engine."""
    rows = [r for r in rows_for(english, value, locale) if kind is None or r.kind == kind]
    assert len(rows) == 1, [r.kind for r in rows]
    return engine.candidate(rows[0])


def skip_reason(english: str, value: str, locale: str, kind: str | None = None) -> str:
    """The skip reason of a row that gets no repair (fails when a repair is offered)."""
    try:
        repair(english, value, locale, kind)
    except fixes.NoFix as why:
        return why.reason_key
    raise AssertionError("a repair was offered")


def no_repair(case: unittest.TestCase, english: str, value: str, locale: str) -> None:
    """Assert that no row of this value gets a repair (it may have no row at all once a check is fixed)."""
    for row in rows_for(english, value, locale):
        with case.assertRaises(fixes.NoFix):
            engine.candidate(row)


class ExtraPlaceholderTests(unittest.TestCase):
    """remove_extra_placeholder: the four deleting shapes, and the rewritten clauses that stay."""

    def test_parenthetical_french_and_arabic(self):
        """after_run.result.check_failed and a bracket group lose the group and the space before it."""
        fix = repair("Problems found", "Problèmes trouvés (code de sortie {code})", "fr")
        self.assertEqual((fix.kind, fix.after, fix.needs_review), ("remove_extra_placeholder", "Problèmes trouvés", True))
        self.assertTrue(fix.before_marks and not fix.after_marks)
        self.assertEqual(repair("Problems found", "تم العثور على مشاكل (رمز الخروج {code})", "ar").after,
                         "تم العثور على مشاكل")

    def test_parenthetical_before_final_punctuation(self):
        """The group goes and the sentence's full stop stays (settings.setup.other shape)."""
        fix = repair("Something needs attention.", "Quelque chose nécessite une attention ({id}).", "fr")
        self.assertEqual(fix.after, "Quelque chose nécessite une attention.")

    def test_trailing_list_after_colon(self):
        """review.generator: English ends with a colon, the value ends ': {files}'; the token goes, the colon stays."""
        english = "The project's generator would put back its saved translations:"
        self.assertEqual(repair(english, "Le générateur rétablirait ses traductions sauvegardées : {files}", "fr").after,
                         "Le générateur rétablirait ses traductions sauvegardées :")

    def test_lead_in_before_colon(self):
        """benchmark.trial.preview.summary: the lead-in that names {model} goes; English starts with {ok}."""
        english = "{ok} ready to use, {held} held. Nothing was written to the project."
        value = "Aperçu avec {model} : {ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet."
        self.assertEqual(repair(english, value, "fr").after,
                         "{ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet.")

    def test_lead_in_equal_to_english_is_allowed_for_a_wordless_text(self):
        """after_run.result.code: the rest is exactly the English '{meaning}', a text with nothing to translate."""
        self.assertEqual(repair("{meaning}", "Code de sortie {code} : {meaning}", "fr").after, "{meaning}")

    def test_bare_count_deleted_and_capital_restored(self):
        """translate.head.waiting.*: the count goes with one space; the capital English starts with is restored."""
        english = "Texts waiting to be translated"
        # A count that opens the sentence is its determiner: refused since the grammar check (row 51).
        self.assertEqual(skip_reason(english, "{count} textes sont en attente de traduction", "fr"), fixes.NO_SAFE_FIX)
        self.assertEqual(repair(english, "يُنتظر ترجمة {count} نصوص", "ar").after, "يُنتظر ترجمة نصوص")

    def test_rewritten_clauses_stay(self):
        """The rows with the token inside a rewritten clause have no shape and no repair."""
        for english, value, locale in (
                ("Download {quant}", "Télécharger {quant}, {size}", "fr"),
                ("Update llama.cpp to build a newer version", "Mettre à jour llama.cpp pour construire {min} ou plus récent", "fr"),
                ("Failed. The step's log shows why.", "Échec avec le code de sortie {code}", "fr"),
                ("New table", "Nouvelle table pour {file} :", "fr")):
            with self.subTest(value=value):
                self.assertEqual(skip_reason(english, value, locale), fixes.NO_SAFE_FIX)

    def test_two_extra_tokens_stay(self):
        """More than one extra placeholder is never a stale leftover rule: nothing is deleted."""
        self.assertEqual(skip_reason("This PC", "Ce PC : {card} avec {card_gb} Go", "fr"), fixes.NO_SAFE_FIX)

    def test_result_that_still_fails_a_check_is_refused(self):
        """A sibling brand finding the deletion cannot clear keeps the whole row out (settings.setup.other)."""
        english = "Something on this PC needs attention. Update Saropa Translate to see what it is."
        rows = [r for r in rows_for(english, "Quelque chose sur ce PC nécessite une attention ({id}).", "fr")
                if r.kind == kinds.PLACEHOLDER]
        with self.assertRaises(fixes.NoFix) as cm:
            engine.candidate(rows[0])
        # English has two sentences and the value one: the sentence-count guard refuses first; either way no repair.
        self.assertIn(cm.exception.reason_key, (fixes.STILL_BROKEN, fixes.NO_SAFE_FIX))


# The French words "lic" "ence" and "Utili" "ser" are split in two literals below only so the repo spelling gate
# (which reads them as British English) does not flag the real French values the test pins.
class LabelTailTests(unittest.TestCase):
    """append_label_placeholder: short labels only."""

    def test_tail_forms(self):
        """The five tail rows of the analysis, French and Arabic."""
        for english, value, locale, want in (
                ("Download {version}", "Télécharger", "fr", "Télécharger {version}"),
                ("Download {version}, {size}", "Télécharger", "fr", "Télécharger {version}, {size}"),
                ("Download {version}, {size}", "تحميل", "ar", "تحميل {version}, {size}"),
                ("Get License Text for {version}", "Obtenir le texte de la lic" "ence", "fr",
                 "Obtenir le texte de la lic" "ence {version}"),
                # Rows 9, 37 (preposition before a name) and 12, 42 (a word lost) are refused: see GrammarGuardTests.
                ("Open Problems for {language}", "المشاكل المفتوحة", "ar", None),
                ("Start Step {step}", "Commencer", "fr", None)):
            with self.subTest(value=value):
                if want is None:
                    self.assertIn(skip_reason(english, value, locale), (fixes.NO_SAFE_FIX, fixes.AMBIGUOUS_POSITION))
                    continue
                fix = repair(english, value, locale)
                self.assertEqual((fix.kind, fix.after, fix.needs_review), ("append_label_placeholder", want, True))

    def test_name_in_the_middle_goes_to_the_end(self):
        """Export {language} Report: the name-like token is appended (weakest rows, marked for review)."""
        self.assertEqual(repair("Export {language} Report", "Exporter le rapport", "fr").after,
                         "Exporter le rapport {language}")
        self.assertEqual(repair("Review Waiting {language} Texts", "مراجعة النصوص قيد الانتظار", "ar").after,
                         "مراجعة النصوص قيد الانتظار {language}")

    def test_sentences_and_mid_label_non_names_stay(self):
        """A sentence, a longer text and a mid-label token that is not a name are left for a person."""
        cases = (
            ("Alerts about new wrong translations are off. Turn on {setting}.",
             "Les alertes concernant les nouvelles traductions erronées sont désactivées. Activez l'interrupteur.", "fr"),
            ("{problem} Press {act}.", "Utilisez la correction pour chaque élément à l'intérieur.", "fr"),
            ("Use {version} for One Language…", "Utili" "ser pour une seule langue", "fr"),
            ("{count} of {checked} saved translations fail the checks and more words here now",
             "Parmi les {checked} traductions sauvegardées, certaines échouent.", "fr"),
        )
        for english, value, locale in cases:
            with self.subTest(english=english):
                self.assertEqual(skip_reason(english, value, locale, kinds.PLACEHOLDER), fixes.AMBIGUOUS_POSITION)

    def test_language_with_the_object_first_is_off(self):
        """Japanese labels put the object first: the data file's off list turns the rule off there."""
        english, value = "Download {version}", "ダウンロード"
        # The general repair's own reason stands: no rule offered a place for the token.
        self.assertEqual(skip_reason(english, value, "ja", kinds.PLACEHOLDER), fixes.AMBIGUOUS_POSITION)


class BrandTests(unittest.TestCase):
    """restore_brand_term and remove_extra_brand."""

    def test_generic_noun_becomes_the_brand(self):
        """The ten noun rows: French l'outil (capital and after 'de') and Arabic الأداة."""
        for english, value, locale, want in (
                ("Saropa Translate keeps this until it is saved to the project.",
                 "L'outil conserve cela jusqu'à ce qu'il soit enregistré dans le projet.", "fr",
                 "Saropa Translate conserve cela jusqu'à ce qu'il soit enregistré dans le projet."),
                ("Saropa Translate keeps this until it is saved to the project.",
                 "يحتفظ الأداة بهذا حتى يتم حفظه في المشروع.", "ar",
                 "يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع."),
                ("Saropa Translate's records", "Les propres enregistrements de l'outil", "fr",
                 "Les propres enregistrements de Saropa Translate"),
                ("Saropa Translate never changes this project, so these stay in Saropa Translate's settings copy.",
                 "Saropa Translate ne modifie jamais ce projet, donc ils restent dans la copie de l'outil.", "fr",
                 "Saropa Translate ne modifie jamais ce projet, donc ils restent dans la copie de Saropa Translate.")):
            with self.subTest(locale=locale, value=value):
                fix = repair(english, value, locale, kinds.BRAND)
                self.assertEqual((fix.kind, fix.after, fix.needs_review), ("restore_brand_term", want, True))

    def test_plural_noun_and_rewritten_sentences_stay(self):
        """finish.history.title (plural 'outils'), sentences that lost the clause and a prefixed noun stay."""
        cases = (
            ("Saropa Translate's record files", "Fichiers d'historique des outils", "fr"),
            ("Saropa Translate's record files", "ملفات سجل الأدوات", "ar"),
            ("VS Code could not open this project in a new window.", "Le projet n'a pas pu être ouvert.", "fr"),
            ("Saropa Translate keeps this.", "يحتفظ بالأداة بهذا.", "ar"),
        )
        for english, value, locale in cases:
            with self.subTest(value=value):
                self.assertEqual(skip_reason(english, value, locale, kinds.BRAND), fixes.NO_SAFE_FIX)

    def test_two_generic_nouns_stay(self):
        """Two occurrences of the noun: which one stands for the brand is not known."""
        english = "Saropa Translate keeps this. Then it ends."
        self.assertEqual(skip_reason(english, "L'outil garde cela. Puis l'outil finit.", "fr", kinds.BRAND),
                         fixes.NO_SAFE_FIX)

    def test_extra_brand_between_words_is_deleted(self):
        """reports.unavailable.other, French and Arabic: the brand English never had goes with one space."""
        english = "Something needed for checking is missing. The Translate screen shows how to fix it."
        # The brand stands directly after a word (mid-clause): a reworded source, refused since row 43.
        self.assertEqual(skip_reason(english, "Quelque chose Saropa manque. L'aperçu montre comment le réparer.", "fr"),
                         fixes.NO_SAFE_FIX)
        # Arabic: the sentence count differs from English (1 against 2), refused since row 13.
        self.assertEqual(skip_reason(english, 'يحتاج شيءٌ Saropa إلى إصلاحه، ويوضح "نظرة عامة" كيفية معالجته.', "ar"),
                         fixes.NO_SAFE_FIX)
        # A brand after a comma that English lacks, in a text with English's sentence count, is still removed.
        fix = repair("The list is empty.", "La liste, Saropa est vide.", "fr")
        self.assertEqual((fix.kind, fix.after), ("remove_extra_brand", "La liste, est vide."))

    def test_extra_brand_at_the_end_or_doubled_stays(self):
        """A brand ending the sentence (no_tool.why) and a brand English also has, doubled (ollama_down), stay."""
        self.assertEqual(skip_reason("The tool files were not found.",
                                     "Les fichiers ne sont pas sur ce PC. Réinstallez-le dans VS Code.", "fr", kinds.BRAND),
                         fixes.NO_SAFE_FIX)
        self.assertEqual(skip_reason("Ollama is not running. Start it with: translate.py engines ollama start.",
                                     "Ollama n'est pas lancé. Lancez-le avec Démarrer Ollama dans Paramètres.", "fr",
                                     kinds.BRAND), fixes.NO_SAFE_FIX)

    def test_brand_list_is_the_effective_one(self):
        """A brand not in the project's list is not a brand: no brand row exists, so nothing is restored for it."""
        english, value = "Acme keeps this.", "L'outil garde cela."
        self.assertFalse([r for r in rows_for(english, value, "fr", dnt=()) if r.kind == kinds.BRAND])
        # Added to the list, the same text becomes a brand row and the noun is replaced by the added term.
        row = [r for r in rows_for(english, value, "fr", dnt=("Acme",)) if r.kind == kinds.BRAND][0]
        self.assertEqual(engine.candidate(row).after, "Acme garde cela.")

    def test_table_lives_in_the_data_file(self):
        """The noun table is data: a language without an entry gets no table-based repair."""
        self.assertIn("fr", rule_common.tables()["brand_nouns"])
        self.assertEqual(skip_reason("Saropa Translate keeps this.", "Das Werkzeug garde cela.", "de", kinds.BRAND),
                         fixes.NO_SAFE_FIX)


# The audited rows of docs/analysis/rule_repair_grammar_check.md: (row number, locale, English, stored value).
# Each ``wrong`` row the rule guards target was a rule repair that wrote or kept a wrong sentence.
REFUSED = (
    (51, 'translate.head.waiting.other', '`remove_extra_placeholder`', 'rule'),
    (12, 'problems.step.start', '`append_label_placeholder`', 'pre-existing + rule'),
    (42, 'problems.step.start', '`append_label_placeholder`', 'pre-existing + rule'),
    (9, 'overview.menu.show_problems', '`append_label_placeholder`', 'pre-existing + rule'),
    (37, 'overview.menu.show_problems', '`append_label_placeholder`', 'pre-existing + rule'),
    (13, 'reports.unavailable.other', '`remove_extra_brand`', 'pre-existing'),
    (15, 'review.generator', '`remove_extra_placeholder`', 'pre-existing'),
    (19, 'after_run.result.check_failed', '`remove_extra_placeholder`', 'pre-existing'),
    (43, 'reports.unavailable.other', '`remove_extra_brand`', 'pre-existing'),
    (47, 'review.generator', '`remove_extra_placeholder`', 'pre-existing'),
    (57, 'after_run.result.check_failed', '`remove_extra_placeholder`', 'pre-existing'),
    (5, 'languages.git.history', '`restore_brand_term`', 'pre-existing'),
    (33, 'languages.git.history', '`restore_brand_term`', 'pre-existing'),
    (11, 'problems.bar.copy', '`restore_brand_term`', 'pre-existing'),
    (40, 'problems.bar.copy', '`restore_brand_term`', 'pre-existing'),
)

# The ``ok`` and acceptable rows that must still repair: (row, locale, English, stored value, repaired value).
KEPT = (
    (2, 'ar', 'Download {version}', 'تحميل', 'تحميل {version}'),
    (3, 'ar', 'Download {version}, {size}', 'تحميل', 'تحميل {version}, {size}'),
    (6, 'ar', 'Show all changed lines', 'أظهر جميع {count} الأسطر التي تم تغييرها', 'أظهر جميع الأسطر التي تم تغييرها'),
    (7, 'ar', 'Export {language} Report', 'تصدير التقرير', 'تصدير التقرير {language}'),
    (8, 'ar', 'Review Waiting {language} Texts', 'مراجعة النصوص قيد الانتظار', 'مراجعة النصوص قيد الانتظار {language}'),
    (10, 'ar', "Saropa Translate never changes this project, so these changes stay in Saropa Translate's settings copy and cannot be saved.", 'لا يغير Saropa Translate هذا المشروع أبدًا، لذا تظل هذه التغييرات في نسخة الأداة ولا يمكن حفظها.', 'لا يغير Saropa Translate هذا المشروع أبدًا، لذا تظل هذه التغييرات في نسخة Saropa Translate ولا يمكن حفظها.'),
    (14, 'ar', 'Saropa Translate keeps this until it is saved to the project.', 'يحتفظ الأداة بهذا حتى يتم حفظه في المشروع.', 'يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع.'),
    (20, 'ar', '{meaning}', 'رمز الخروج {code}: {meaning}', '{meaning}'),
    (26, 'fr', 'Download {version}', 'Télécharger', 'Télécharger {version}'),
    (27, 'fr', 'Download {version}, {size}', 'Télécharger', 'Télécharger {version}, {size}'),
    (35, 'fr', 'Export {language} Report', 'Exporter le rapport', 'Exporter le rapport {language}'),
    (36, 'fr', 'Review Waiting {language} Texts', 'Revue des textes en attente', 'Revue des textes en attente {language}'),
    (38, 'fr', "Saropa Translate never changes this project, so these changes stay in Saropa Translate's settings copy and cannot be saved.", "Saropa Translate ne modifie jamais ce projet, donc ces modifications restent dans la copie de l'outil et ne peuvent pas être enregistrées.", 'Saropa Translate ne modifie jamais ce projet, donc ces modifications restent dans la copie de Saropa Translate et ne peuvent pas être enregistrées.'),
    (44, 'fr', 'Saropa Translate keeps this until it is saved to the project.', "L'outil conserve cela jusqu'à ce qu'il soit enregistré dans le projet.", "Saropa Translate conserve cela jusqu'à ce qu'il soit enregistré dans le projet."),
    (58, 'fr', '{meaning}', 'Code de sortie {code} : {meaning}', '{meaning}'),
    (25, 'fr', '{ok} ready to use, {held} held back. Nothing has been written to the project.', "Aperçu avec {model} : {ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet.", "{ok} prêt à l'emploi, {held} retenu. Rien n'a été écrit dans le projet."),
)


class GrammarGuardTests(unittest.TestCase):
    """The audit's guards: a rule refuses a row whose text is a stale translation instead of writing a wrong sentence."""

    def test_audited_wrong_rows_are_refused(self):
        """Rows 51, 12, 42, 9, 37, 13, 15, 19, 43, 47, 57, 5, 33, 11, 40: no repair, a skip reason instead."""
        for row, locale, english, value in REFUSED:
            with self.subTest(row=row, locale=locale):
                rows = rows_for(english, value, locale)
                self.assertTrue(rows, "the row must still produce a finding so the brief and checker keep it")
                for item in rows:
                    with self.assertRaises(fixes.NoFix) as cm:
                        engine.candidate(item)
                    # The ordinary skip reasons, shown as 'needs a person' by the preview and the after_run flow.
                    self.assertIn(cm.exception.reason_key, (fixes.NO_SAFE_FIX, fixes.AMBIGUOUS_POSITION))

    def test_audited_ok_rows_still_repair(self):
        """The ok and acceptable rows keep the exact repair they had (guards are not wider than the audit)."""
        for row, locale, english, value, after in KEPT:
            with self.subTest(row=row, locale=locale):
                rows = rows_for(english, value, locale)
                self.assertTrue(rows)
                self.assertEqual(engine.candidate(rows[0]).after, after)

    def test_sentence_count(self):
        """Marks followed by space or end count; dots in names and menu paths do not; a closing colon counts."""
        count = rule_common.sentence_count
        self.assertEqual(count("Found problems. The step's log lists them."), 2)
        self.assertEqual(count("Found problems"), 1)
        self.assertEqual(count("Edit model_registry.json now"), 1)
        self.assertEqual(count("Fix it. Its files:"), 2)
        self.assertEqual(count("Fix it. Its files: {files}"), 2)
        self.assertEqual(count(""), 0)

    def test_opens_sentence(self):
        """A position at the text start or after a sentence mark opens a sentence; one after a word does not."""
        self.assertTrue(rule_common.opens_sentence("{count} items", 0))
        self.assertTrue(rule_common.opens_sentence("Done. {count} items", 6))
        self.assertFalse(rule_common.opens_sentence("Show all {count} items", 9))

    def test_connector_preposition_is_data(self):
        """The preposition list of the label guard lives in the data file, not in code."""
        self.assertIn("for", rule_common.tables()["label_tail"]["connector_prepositions"])

    def test_non_name_token_after_preposition_still_repairs(self):
        """'for {version}' keeps its repair: only name-like tokens (language, locale) need a connector."""
        self.assertEqual(repair("Get Notes for {version}", "Obtenir les notes", "fr").after,
                         "Obtenir les notes {version}")


class LabelInfinitiveTests(unittest.TestCase):
    """restore_label_infinitive: French imperatives and 'Mise à jour'."""

    def test_imperatives_become_infinitives(self):
        """The ten -ez rows of the analysis, capital and placeholders kept."""
        for english, value, want in (
                ("Choose {tag}", "Choisissez {tag}", "Choisir {tag}"),
                ("Filter the list", "Filtrez la liste", "Filtrer la liste"),
                ("Keep \"{word}\"", "Gardez \"{word}\"", "Garder \"{word}\""),
                ("Keep {count} Text", "Gardez {count}", "Garder {count}"),
                ("Unlock {count} Texts", "Débloquez {count} textes", "Débloquer {count} textes"),
                ("Check again now", "Vérifiez à nouveau maintenant", "Vérifier à nouveau maintenant"),
                ("Try {version}", "Essayez {version}", "Essayer {version}"),
                ("Check the engine", "Vérifiez le moteur", "Vérifier le moteur")):
            with self.subTest(value=value):
                fix = repair(english, value, "fr")
                self.assertEqual((fix.kind, fix.after, fix.needs_review), ("restore_label_infinitive", want, True))

    def test_participle_test_is_shared_with_the_check(self):
        """A three-letter '-ed' word ("red") is no participle in the check, so the repair fixes it too."""
        from hub.validate.format import is_participle  # noqa: PLC0415
        self.assertFalse(is_participle("red"))
        self.assertTrue(is_participle("failed"))
        fix = repair("Keep red", "Gardez rouge", "fr")
        self.assertEqual(fix.after, "Garder rouge")

    def test_mise_a_jour(self):
        """'Mise à jour' at the start becomes 'Mettre à jour'; 'de l'' is dropped."""
        for english, value, want in (
                ("Update {version}", "Mise à jour {version}", "Mettre à jour {version}"),
                ("Update 1 Report", "Mise à jour 1 Rapport", "Mettre à jour 1 Rapport"),
                ("Update Entry", "Mise à jour de l'entrée", "Mettre à jour l'entrée")):
            with self.subTest(value=value):
                self.assertEqual(repair(english, value, "fr").after, want)

    def test_unlisted_verb_and_other_languages_stay(self):
        """A verb not in the table, an irregular imperative never guessed, and a language without a table."""
        self.assertEqual(skip_reason("Open Problems", "Problèmes Ouverts", "fr"), fixes.NO_SAFE_FIX)
        self.assertEqual(skip_reason("Open {x}", "Zorbez {x}", "fr"), fixes.NO_SAFE_FIX)
        self.assertEqual(skip_reason("Choose {tag}", "Elija {tag}", "es"), fixes.NO_SAFE_FIX)

    def test_a_status_label_is_not_rewritten(self):
        """An English status ('Update available') is not a button, so its translation is left alone."""
        fix_or_reason = skip_reason("Update available", "Mise à jour disponible", "fr")
        self.assertEqual(fix_or_reason, fixes.NO_SAFE_FIX)


class GlossTests(unittest.TestCase):
    """remove_english_gloss."""

    def test_undo_and_check_id(self):
        """The two real rows: the bracketed English after an Arabic phrase is removed with the space before it."""
        english = "Not undone: {files} changed after this run, and Undo never overwrites a later change."
        value = 'غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية "إلغاء" (Undo) بإعادة كتابة أي تغيير لاحق.'
        fix = repair(english, value, "ar")
        self.assertEqual(fix.after, value.replace(" (Undo)", ""))
        self.assertEqual(fix.kind, "remove_english_gloss")
        english = "Group the findings by check id, explain each group with explain_check."
        value = "قم بتجميع النتائج حسب معرف التحقق (check id)، وشرح كل مجموعة باستخدام explain_check."
        self.assertEqual(repair(english, value, "ar").after, value.replace(" (check id)", ""))

    def test_literal_name_in_brackets_is_kept(self):
        """(cwd) has no vowel: it is the literal setting name, not a gloss."""
        english = ("Did not start: the working folder {folder} is not in the project. Create it, or change cwd in the "
                   "step's settings.")
        value = ("لم يتم البدء: مجلد العمل {folder} غير موجود في المشروع. قم بإنشائه، أو غير مسار العمل الحالي (cwd) "
                 "في إعدادات الخطوة.")
        no_repair(self, english, value, "ar")

    def test_bracket_the_english_itself_has_is_kept(self):
        """English with its own '(Undo)' is not a gloss, and a gloss after Latin text is ordinary text."""
        no_repair(self, "Press (Undo) to go back.", "اضغط (Undo) للعودة.", "ar")
        no_repair(self, "Press Undo to go back.", "Press the Undo button (Undo) to go back.", "ar")


class CodeTokenTests(unittest.TestCase):
    """restore_code_name and restore_command_words."""

    def test_mangled_file_name(self):
        """engines.opt.registry (fr): the name with a translated prefix is the English file name again."""
        english = "model registry JSON (default: the tracked model_registry.json)"
        value = "registre de modèles JSON (par défaut : le modèle_tracked_model_registry.json)"
        fix = repair(english, value, "fr")
        self.assertEqual((fix.kind, fix.after, fix.needs_review),
                         ("restore_code_name", "registre de modèles JSON (par défaut : le model_registry.json)", True))

    def test_name_with_path_and_sentence_dot_is_left(self):
        """Fix: 'scripts/model_registry.json.' is correct (path before, sentence dot after) and was cut to the name."""
        english = "Edit the tracked model_registry.json file."
        from hub.repair import code_token_fix  # noqa: PLC0415
        from hub.validate import ValidateContext  # noqa: PLC0415
        with self.assertRaises(fixes.NoFix):
            code_token_fix.code_name_fix(english, "Modifiez le fichier scripts/model_registry.json.",
                                         ValidateContext("fr", "generic"))

    def test_glue_is_removed_but_the_dot_is_kept(self):
        """Only the glued letters go; the sentence dot stays after the restored name."""
        english = "Edit the tracked model_registry.json file."
        from hub.repair import code_token_fix  # noqa: PLC0415
        from hub.validate import ValidateContext  # noqa: PLC0415
        fix = code_token_fix.code_name_fix(english, "Modifiez le modèle_model_registry.json. Merci",
                                           ValidateContext("fr", "generic"))
        self.assertEqual(fix.after, "Modifiez le model_registry.json. Merci")

    def test_correct_file_name_is_left(self):
        """The Arabic row of the same key has the name right and nothing to restore."""
        english = "model registry JSON (default: the tracked model_registry.json)"
        value = "سجل الموديلات JSON (الافتراضي: model_registry.json المسار)"
        no_repair(self, english, value, "ar")

    def test_translated_subcommand(self):
        """setup.instr.choose_model (ar): both translated subcommands go back to table and choose."""
        english = "Choose a model: python scripts/translate.py models table, then python scripts/translate.py models choose."
        value = "اختر نموذجًا: python scripts/translate.py models الجدول، ثم python scripts/translate.py models اختر."
        fix = repair(english, value, "ar")
        self.assertEqual(fix.after, "اختر نموذجًا: python scripts/translate.py models table، ثم "
                                    "python scripts/translate.py models choose.")
        self.assertEqual((fix.kind, fix.needs_review), ("restore_command_words", True))

    def test_correct_commands_between_arabic_words_are_left(self):
        """The five false positives (commands intact) have no damage, so no text is changed."""
        for english, value in (
                ("Next: install llama.cpp (translate.py llamacpp install).",
                 "التالي: تثبيت llama.cpp (translate.py llamacpp install)."),
                ("To undo: translate.py restore {project} --run {run} --apply",
                 "للتراجع: translate.py restore {project} --run {run} --apply")):
            with self.subTest(value=value):
                no_repair(self, english, value, "ar")

    def test_untranslatable_row_models_quality_stays(self):
        """models.quality.row (labels left English, no command): no rule applies and the row keeps its reason."""
        english = "[{source}] {test} locale {locale}: {metric}; domain: {domain}; judge: {judge}"
        value = "[{source}] {test} locale {locale}: {metric}؛ domain: {domain}؛ judge: {judge}"
        no_repair(self, english, value, "ar")


class PlanTests(unittest.TestCase):
    """The plan: soft rows appear only with a repair, and the document names the rule."""

    def test_soft_row_without_a_rule_is_not_listed_as_skipped(self):
        """A French label no table covers is a warning, not a broken text: no skipped row, no repair."""
        rows = [engine.Row(r.problem_id, r.kind, r.checks, SimpleNamespace(path="f", locale="fr"), r.entry,
                           SimpleNamespace(), r.ctx) for r in rows_for("Open Problems", "Problèmes Ouverts", "fr")]
        self.assertTrue(rows)
        result = engine.plan(rows)
        self.assertEqual((result.repairs, result.skipped), ([], []))

    def test_repair_row_names_its_rule(self):
        """repair.v1 repairs[] gains an additive ``rule`` object for a rule repair, with a catalog sentence."""
        configure(locale="en")
        rows = rows_for("Choose {tag}", "Choisissez {tag}", "fr")
        rows = [engine.Row(r.problem_id, r.kind, r.checks, SimpleNamespace(path="f", locale="fr"), r.entry,
                           SimpleNamespace(), r.ctx) for r in rows]
        doc = engine.plan(rows).as_dict()["repairs"][0]
        self.assertEqual(doc["rule"]["id"], "restore_label_infinitive")
        self.assertTrue(doc["rule"]["table_based"])
        self.assertNotIn("repair.rule", doc["rule"]["summary"])
        self.assertTrue(doc["needs_review"] and doc["revalidated"])

    def test_older_repair_kinds_have_no_rule_object(self):
        """The existing kinds keep their exact document (no ``rule`` key)."""
        rows = [engine.Row("p-1", kinds.PLACEHOLDER, frozenset({"parity.count"}), SimpleNamespace(path="f", locale="de"),
                           SimpleNamespace(english="{count} contacts", value="{anzahl} Kontakte", key="a"), SimpleNamespace(),
                           ValidateContext("de", "generic"))]
        self.assertNotIn("rule", engine.plan(rows).as_dict()["repairs"][0])


class SpanGuardTests(unittest.TestCase):
    """``span_guard``: a rule repair may change only its stated span and leave no structural defect.

    The accepted cases are real stored values the preview offers (docs/analysis/rule_repair_audit.md); the refused
    cases are those same values with one extra change, the kind of defect a faulty rule could make.
    """

    # The effective brand list of the real rows (the project adds "Saropa Translate" to the shipped "Saropa").
    BRANDS = ("Saropa Translate", "Saropa")

    # (kind, English, before, after, locale): one real row of each rule kind.
    REAL = (
        ("remove_extra_placeholder", "Found problems. The step's log lists them.",
         "Problèmes trouvés (code de sortie {code})", "Problèmes trouvés", "fr"),
        ("remove_extra_placeholder", "Texts are waiting to be translated",
         "{count} textes sont en attente de traduction", "Textes sont en attente de traduction", "fr"),
        ("remove_extra_placeholder", "{meaning}", "رمز الخروج {code}: {meaning}", "{meaning}", "ar"),
        ("append_label_placeholder", "Download {version}, {size}", "Télécharger", "Télécharger {version}, {size}", "fr"),
        ("restore_brand_term", "Saropa Translate's records", "Les propres enregistrements de l'outil",
         "Les propres enregistrements de Saropa Translate", "fr"),
        ("restore_brand_term", "Saropa Translate keeps this until it is saved to the project.",
         "يحتفظ الأداة بهذا حتى يتم حفظه في المشروع.", "يحتفظ Saropa Translate بهذا حتى يتم حفظه في المشروع.", "ar"),
        ("remove_extra_brand", "Something needed for checking is missing. The Translate screen shows how to fix it.",
         "Quelque chose Saropa manque. L'aperçu montre comment le réparer.",
         "Quelque chose manque. L'aperçu montre comment le réparer.", "fr"),
        ("restore_label_infinitive", "Update Entry", "Mise à jour de l'entrée", "Mettre à jour l'entrée", "fr"),
        ("restore_label_infinitive", "Keep {count} Texts", "Gardez {count}", "Garder {count}", "fr"),
        ("remove_english_gloss", "Not undone: {files} changed after this run, and Undo never overwrites a later change.",
         "غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية \"إلغاء\" (Undo) بإعادة كتابة أي تغيير لاحق.",
         "غير مُعادِلة: تم تغيير {files} بعد هذه التشغيل، ولا تقوم عملية \"إلغاء\" بإعادة كتابة أي تغيير لاحق.", "ar"),
        ("restore_code_name", "model registry JSON (default: the tracked model_registry.json)",
         "registre de modèles JSON (par défaut : le modèle_tracked_model_registry.json)",
         "registre de modèles JSON (par défaut : le model_registry.json)", "fr"),
        ("restore_command_words", "Choose a model: python scripts/translate.py models table, then python scripts/translate.py models choose.",
         "اختر نموذجًا: python scripts/translate.py models الجدول، ثم python scripts/translate.py models اختر.",
         "اختر نموذجًا: python scripts/translate.py models table، ثم python scripts/translate.py models choose.", "ar"),
    )

    def test_real_rows_pass(self):
        """Each real repair of every rule kind is exactly its stated span: nothing is refused."""
        for kind, english, before, after, locale in self.REAL:
            with self.subTest(kind=kind, before=before):
                self.assertIsNone(span_guard.violation(kind, english, before, after, locale, brands=self.BRANDS))

    def test_wider_rewrite_is_refused(self):
        """The real value with one more word changed, per rule kind, is refused."""
        refused = (
            # Another word rewritten beside the deleted parenthetical.
            ("remove_extra_placeholder", "Found problems. The step's log lists them.",
             "Problèmes trouvés (code de sortie {code})", "Problèmes détectés"),
            # Text (not only the placeholder) appended.
            ("append_label_placeholder", "Download {version}, {size}", "Télécharger", "Télécharger la {version}, {size}"),
            # A word of the sentence replaced, not the generic noun.
            ("restore_brand_term", "Saropa Translate's records", "Les propres enregistrements de l'outil",
             "Les Saropa Translate enregistrements de l'outil"),
            # A second edit in the middle of the label.
            ("restore_label_infinitive", "Keep {count} Texts", "Gardez {count} textes", "Garder {count} Textes"),
            # A word of the sentence cut with the gloss.
            ("remove_english_gloss", "Group the findings by check id",
             "تجميع النتائج حسب معرف التحقق (check id)", "تجميع حسب معرف التحقق"),
            # A piece of prose replaced beside the code name.
            ("restore_code_name", "model registry JSON (default: the tracked model_registry.json)",
             "registre de modèles JSON (par défaut : le modèle_tracked_model_registry.json)",
             "registre de modèle JSON (par défaut : le model_registry.json)"),
        )
        for kind, english, before, after in refused:
            with self.subTest(kind=kind):
                self.assertIsNotNone(span_guard.violation(kind, english, before, after, "fr", brands=self.BRANDS))

    def test_brand_restore_needs_a_whole_brand_term(self):
        """The inserted text must be a whole term of the brand list, not any substring of the English (bug: "e")."""
        english = "Saropa Translate's records"
        before = "Les propres enregistrements de l'outil"
        # A whole term of the given list passes (the table noun "l'outil" leaves, the brand arrives).
        good = "Les propres enregistrements de Saropa Translate"
        self.assertIsNone(span_guard.violation("restore_brand_term", english, before, good, "fr",
                                               brands=("Saropa Translate", "Saropa")))
        # A substring of the English that is no term ("e") is refused although the English holds it.
        bad = "Les propres enregistrements de e"
        self.assertIsNotNone(span_guard.violation("restore_brand_term", english, before, bad, "fr",
                                                  brands=("Saropa Translate", "Saropa")))
        # A real term that is not on the effective list (switched off) is refused too.
        self.assertIsNotNone(span_guard.violation("restore_brand_term", english, before, good, "fr", brands=("Other",)))

    def test_table_words_are_built_once(self):
        """The rule tables' word set is cached: a second row does not rebuild it."""
        span_guard._table_words.cache_clear()  # noqa: SLF001
        first = span_guard._table_words()  # noqa: SLF001
        self.assertIs(first, span_guard._table_words())  # noqa: SLF001
        self.assertEqual(span_guard._table_words.cache_info().misses, 1)  # noqa: SLF001

    def test_structure_defects_are_refused(self):
        """A double space, a stray mark, a truncated word and a new script are refused whatever the rule."""
        english, before = "Download {version}, {size}", "Télécharger"
        for after in ("Télécharger  {version}, {size}", "Télécharger {version}, {size},", "Télécharger {version}, {size} ,",
                      "Télécharg {version}, {size}", "Télécharger {version}, {size} 下载"):
            with self.subTest(after=after):
                self.assertIsNotNone(span_guard.structure_violation(english, before, after))
        self.assertIsNone(span_guard.structure_violation(english, before, "Télécharger {version}, {size}"))

    def test_engine_refuses_a_rule_that_rewrites_more_than_its_span(self):
        """A rule whose result passes every validator but also changes a second word is refused with its own reason."""
        english, value = "Found problems. The step's log lists them.", "Problèmes trouvés (code de sortie {code})"
        wider = rule_common.diff_fix(placeholder_extra_fix.EXTRA_PLACEHOLDER, value, "Problèmes détectés")
        rows = [r for r in rows_for(english, value, "fr") if r.kind == kinds.PLACEHOLDER]
        with mock.patch.object(placeholder_extra_fix, "extra_fix", return_value=wider):
            with self.assertRaises(fixes.NoFix) as cm:
                engine.candidate(rows[0])
        self.assertEqual(cm.exception.reason_key, fixes.SPAN_EXCEEDED)
        # The real rule, unpatched, refuses this stale row since the grammar check (row 57: 2 sentences against 1).
        with self.assertRaises(fixes.NoFix) as again:
            engine.candidate(rows[0])
        self.assertEqual(again.exception.reason_key, fixes.NO_SAFE_FIX)


class EndToEndTests(unittest.TestCase):
    """preview and apply on a temp project: backup, Undo (the backup holds the old file), and the rule in the JSON."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def test_preview_apply_and_backup(self):
        """A French label, an infinitive label and a brand noun are fixed with a backup that holds the old file."""
        english = {"dl": "Download {version}", "keep": "Keep {count} Text",
                   "bar": "Saropa Translate keeps this until it is saved.", "warn": "Open Problems"}
        french = {"dl": "Télécharger", "keep": "Gardez {count}", "bar": "L'outil conserve cela jusqu'à l'enregistrement.",
                  "warn": "Problèmes Ouverts"}
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            project = wp.make_project(tmp, english, {"fr": dict(french)}, dnt_terms=("Saropa Translate",))
            hub = tmp / "hub"
            hub.mkdir()
            register.add(hub, project.root, project.name)
            register.set_approval(hub, project.name, True)
            backups = tmp / "backups"

            def cli(*args):
                return wp.run_cli(repair_cli, ["--settings-dir", str(hub), project.name, *args,
                                               "--backup-root", str(backups)])

            code, out, err = cli("--preview", "--json")
            self.assertEqual(code, 0, err)
            doc = json.loads(out)
            rules = {r["key"]: r["rule"]["id"] for r in doc["repairs"]}
            self.assertEqual(rules, {"dl": "append_label_placeholder", "keep": "restore_label_infinitive",
                                     "bar": "restore_brand_term"})
            self.assertTrue(all(r["needs_review"] for r in doc["repairs"]))
            # The warning with no rule is not listed as a skipped problem.
            self.assertNotIn("warn", {s.get("key") for s in doc["skipped"]})
            before = wp.locale_values(project, "fr")
            self.assertEqual(before, french)
            select = tmp / "select.json"
            select.write_text(json.dumps([r["id"] for r in doc["repairs"]]), encoding="utf-8")
            code, out, err = cli("--apply", "--select", str(select), "--json")
            self.assertEqual(code, 0, err)
            applied = json.loads(out)
            self.assertEqual(len(applied["written"]), 3)
            self.assertEqual(sorted(applied["rules"].values()),
                             ["append_label_placeholder", "restore_brand_term", "restore_label_infinitive"])
            after = wp.locale_values(project, "fr")
            self.assertEqual((after["dl"], after["keep"]), ("Télécharger {version}", "Garder {count}"))
            self.assertEqual(after["bar"], "Saropa Translate conserve cela jusqu'à l'enregistrement.")
            self.assertEqual(after["warn"], french["warn"])
            # Undo: the run's backup holds the file as it was before the repairs.
            backup_file = Path(applied["backup"]) / wp.ref("fr").path
            self.assertEqual(json.loads(backup_file.read_text(encoding="utf-8")), french)


class OverlapRuleTests(unittest.TestCase):
    """The after-run rule for ``icu.selector_overlap``: the overridden plural branch is cut through ``engine.candidate``."""

    ENGLISH = "{count, plural, =1{1 item} other{{count} items}}"
    FA = ("{count, plural, =1{\u06f1 \u0645\u0648\u0631\u062f} one{{count} \u0645\u0648\u0631\u062f} "
          "other{{count} \u0645\u0648\u0631\u062f}}")

    @staticmethod
    def row(english: str, value: str, locale: str) -> engine.Row:
        """The plural row of an ARB value (profile ``arb``: the overlap check exists only there)."""
        ctx = ValidateContext(locale=locale, profile="arb", dnt_terms=())
        found = [f for f in validate(english, value, ctx) if kinds.kind_of(f) == kinds.PLURAL]
        entry = SimpleNamespace(english=english, value=value, key="k")
        return engine.Row("p-0000000000000000", kinds.PLURAL, frozenset(f.check_id for f in found), None, entry, None, ctx)

    def test_overlap_is_registered_as_a_rule_with_its_target(self):
        """The kind is a rule repair aimed at the overlap check, so Undo and the rule summary apply to it."""
        self.assertEqual(engine.RULE_TARGETS["remove_plural_overlap"], "icu.selector_overlap")
        self.assertTrue(engine.rule_info("remove_plural_overlap")["summary"])

    def test_persian_pair_is_repaired_and_clears_the_check(self):
        """The Persian warning shape: "=1" is cut, "one" keeps {count}, and the overlap finding is gone."""
        row = self.row(self.ENGLISH, self.FA, "fa")
        self.assertIn("icu.selector_overlap", row.checks)
        fix = engine.candidate(row)
        self.assertEqual(fix.kind, "remove_plural_overlap")
        self.assertNotIn("=1", fix.after)
        self.assertIn("one{{count}", fix.after)
        # A removal changes nothing the app shows, so nothing is flagged for review.
        self.assertFalse(fix.needs_review)
        ctx = row.ctx
        self.assertNotIn("icu.selector_overlap", {f.check_id for f in validate(self.ENGLISH, fix.after, ctx)})

    def test_pair_that_cannot_be_cut_safely_is_skipped(self):
        """A kept text without the count (written first, "=1" after it) has no safe cut and stays on Problems."""
        value = "{count, plural, one{{count} a} =1{fixed words} other{{count} c}}"
        with self.assertRaises(fixes.NoFix):
            engine.candidate(self.row("{count, plural, one{1 item} other{{count} items}}", value, "fr"))


if __name__ == "__main__":
    unittest.main()
