"""Put back the singular plural wording a run dropped, from the run's backup (``restore --singular``).

Why (bug: contacts plural_singular_text_dropped_by_redo): a redo wrote
``one{...}`` worded like ``other`` over a French value whose ``=1`` text was
the only singular wording. The new value passes every check, so Fix Plurals
(``fixes.plural_fix``) has no row to repair and cannot restore the text: the
first test pins that. The recovery reads the run's backup as the evidence
(``fixes.restore_singular_fix``) and writes one run of its own that the
ordinary ``restore --run`` undoes. Temp folders only; no model runs.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import restore as restore_cli  # noqa: E402
from hub.repair import fixes  # noqa: E402
from hub.validate import ValidateContext  # noqa: E402
from hub.write.commit import commit_value, end_run  # noqa: E402

EN = "Linked with {count, plural, =1{1 other record} other{{count} other records}}"
# The contacts value before the redo (HEAD), and what the redo left.
BEFORE = ("Lié avec {count, plural, =1{1 autre enregistrement} one{{count} autres dossiers} "
          "other{{count} autres dossiers}}")
COLLAPSED = "Lié avec {count, plural, one{{count} autres dossiers} other{{count} autres dossiers}}"
# The recovery: the old singular words, with the count in place of the digit.
RECOVERED = "Lié avec {count, plural, one{{count} autre enregistrement} other{{count} autres dossiers}}"
# An old "=1" text with no digit to turn into the count ("Un").
NO_DIGIT_BEFORE = "{count, plural, =1{Un dossier} one{{count} dossiers} other{{count} dossiers}}"
NO_DIGIT_AFTER = "{count, plural, one{{count} dossiers} other{{count} dossiers}}"
# The same loss where the value holds no keyword form: the old "=1" text sits in an exact "=1" form.
EXACT_BEFORE = "{count, plural, =1{Un dossier} other{{count} dossiers}}"
EXACT_AFTER = "{count, plural, =1{{count} dossiers} other{{count} dossiers}}"
EXACT_EN = "{count, plural, =1{One file} other{{count} files}}"


class PluralFixTests(unittest.TestCase):
    """Fix Plurals cannot see the dropped text; the recovery function can."""

    def ctx(self) -> ValidateContext:
        """The context a French ARB value is judged under."""
        return ValidateContext(locale="fr", profile="arb")

    def test_plural_fix_does_not_restore_the_dropped_text(self):
        """The collapsed value has no missing form: plural_fix has nothing to add and raises no_safe_fix."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.plural_fix(EN, COLLAPSED, self.ctx())
        self.assertEqual(caught.exception.reason_key, fixes.NO_SAFE_FIX)

    def test_recovery_puts_the_old_singular_words_back(self):
        """The old "=1" text becomes the keyword form with the count, from the old value."""
        fix = fixes.restore_singular_fix(BEFORE, COLLAPSED, "arb", "fr", EN)
        self.assertEqual(fix.after, RECOVERED)
        self.assertTrue(fix.needs_review)

    def test_nothing_lost_has_no_recovery(self):
        """A value that kept its singular wording is not rewritten."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.restore_singular_fix(BEFORE, RECOVERED, "arb", "fr", EN)
        self.assertEqual(caught.exception.reason_key, fixes.NO_SAFE_FIX)

    def test_old_text_without_a_digit_needs_a_person(self):
        """"Un dossier" is right for 1 only; no text is guessed for the other counts of "one"."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.restore_singular_fix(NO_DIGIT_BEFORE, NO_DIGIT_AFTER, "arb", "fr",
                                       "{count, plural, =1{One file} other{{count} files}}")
        self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)


class NoDigitTargetTests(unittest.TestCase):
    """A no-digit old text is restored word for word only into an exact form shown for its own count."""

    def test_no_digit_text_into_an_exact_form_shown_for_its_own_count_is_restored_verbatim(self):
        """A language whose "=1" is shown for 1 alone: "Un dossier" is right as it stands, no person needed."""
        # The guard only flags languages that spread, so its finding is taken from French and judged as German.
        from hub.write import singular_guard  # noqa: PLC0415
        found = singular_guard.lost_pairs(EXACT_BEFORE, EXACT_AFTER, "arb", "fr", EXACT_EN)
        self.assertTrue(found)
        with mock.patch.object(singular_guard, "lost_pairs", return_value=found):
            fix = fixes.restore_singular_fix(EXACT_BEFORE, EXACT_AFTER, "arb", "de", EXACT_EN)
        self.assertEqual(fix.after, "{count, plural, =1{Un dossier} other{{count} dossiers}}")
        self.assertTrue(fix.needs_review)

    def test_no_digit_text_into_an_exact_form_that_spreads_still_needs_a_person(self):
        """French "=1" is also shown for 0, so "Un dossier" would be wrong there: listed for a person."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.restore_singular_fix(EXACT_BEFORE, EXACT_AFTER, "arb", "fr", EXACT_EN)
        self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)

    def test_no_digit_text_into_the_one_keyword_still_needs_a_person(self):
        """The "one" keyword also covers 0 (French) and 21 (Russian): refused for any locale."""
        with self.assertRaises(fixes.NoFix) as caught:
            fixes.restore_singular_fix(NO_DIGIT_BEFORE, NO_DIGIT_AFTER, "arb", "ru",
                                       "{count, plural, =1{One file} other{{count} files}}")
        self.assertEqual(caught.exception.reason_key, fixes.PLURAL_NEEDS_WORDS)

    def test_digit_text_is_unchanged(self):
        """An old text with its digit still becomes the keyword form with the count."""
        fix = fixes.restore_singular_fix(BEFORE, COLLAPSED, "arb", "fr", EN)
        self.assertEqual(fix.after, RECOVERED)


class RestoreSingularTests(unittest.TestCase):
    """``restore --run ID --singular``: preview, apply with a backup, Undo."""

    def setUp(self):
        """A French value, then a run that collapses it (an imported-tier write, so the guard lets it through)."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"k": EN, "other": "Hello"},
                                       {"fr": {"k": BEFORE, "other": "Bonjour"}}, profile="arb")
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"
        self.name = wp.approve(self.hub, self.project)
        commit_value(self.project, wp.ref("fr"), "k", "fr", COLLAPSED, wp.importer(), run_id="redo-1")
        # The same run also made a good change that a whole-run restore would undo.
        commit_value(self.project, wp.ref("fr"), "other", "fr", "Salut", wp.importer(), run_id="redo-1")
        end_run("redo-1")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def cli(self, *extra: str) -> tuple[int, dict]:
        """Run ``restore redo-1 --singular --json`` with *extra* arguments; returns (exit code, document)."""
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run", "redo-1",
                                                  "--singular", "--json", "--backup-root", str(self.backups),
                                                  *extra])
        self.assertTrue(out.strip(), err)
        return code, json.loads(out)

    def stored(self, key: str) -> str:
        """One French value on disk."""
        return wp.locale_values(self.project, "fr")[key]

    def test_preview_writes_nothing(self):
        """The preview lists the one text and leaves the file alone."""
        code, doc = self.cli()
        self.assertEqual(code, 0)
        self.assertEqual([(i["key"], i["after"]) for i in doc["items"]], [("k", RECOVERED)])
        self.assertEqual(self.stored("k"), COLLAPSED)

    def test_apply_restores_only_the_singular_text_and_undo_takes_it_back(self):
        """The apply keeps the run's other change; its own run id undoes exactly the recovery."""
        code, doc = self.cli("--apply")
        self.assertEqual((code, doc["restored"]), (0, 1))
        self.assertEqual(self.stored("k"), RECOVERED)
        # The run's good change is kept, which a whole-run restore would have undone.
        self.assertEqual(self.stored("other"), "Salut")
        # The ordinary Undo of the recovery's own run.
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run",
                                                  doc["restore_run"], "--apply", "--json",
                                                  "--backup-root", str(self.backups)])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.stored("k"), COLLAPSED)
        self.assertEqual(self.stored("other"), "Salut")

    def test_text_changed_since_the_run_is_left_alone(self):
        """A later edit is never overwritten by the recovery."""
        commit_value(self.project, wp.ref("fr"), "k", "fr", SINGULAR_EDIT, wp.importer(), run_id="later")
        end_run("later")
        code, doc = self.cli("--apply")
        self.assertEqual(doc["restored"] if "restored" in doc else 0, 0)
        self.assertEqual(self.stored("k"), SINGULAR_EDIT)

    def test_preview_document_carries_what_the_review_card_reads(self):
        """The Review screen's card reads kind, items[resource,key,locale,current,after] and needs_words[]."""
        _, doc = self.cli()
        self.assertEqual((doc["schema"], doc["kind"], doc["run"]), ("restore.v1", "singular", "redo-1"))
        item = doc["items"][0]
        self.assertEqual({"resource", "key", "locale", "current", "after"}, set(item))
        self.assertEqual((item["current"], doc["needs_words"]), (COLLAPSED, []))

    def test_apply_document_names_the_run_the_undo_button_takes_back(self):
        """The card offers Undo from restore_run and shows restored; both must be in the apply document."""
        _, doc = self.cli("--apply")
        self.assertEqual((doc["kind"], doc["restored"]), ("singular", 1))
        self.assertTrue(doc["restore_run"].startswith("restore-"))


class RestoreSingularNeedsWordsTests(unittest.TestCase):
    """A dropped text with no digit to turn into the count is listed for a person, not guessed."""

    def test_no_digit_text_is_listed_in_needs_words_with_no_item(self):
        """The preview has no item for it and one needs_words entry naming where it is."""
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            en = "{count, plural, =1{One file} other{{count} files}}"
            project = wp.make_project(tmp, {"k": en}, {"fr": {"k": NO_DIGIT_BEFORE}}, profile="arb")
            hub, backups = tmp / "hub", tmp / "backups"
            name = wp.approve(hub, project)
            commit_value(project, wp.ref("fr"), "k", "fr", NO_DIGIT_AFTER, wp.importer(), run_id="redo-2")
            end_run("redo-2")
            code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(hub), name, "--run", "redo-2",
                                                      "--singular", "--json", "--backup-root", str(backups)])
            doc = json.loads(out)
            self.assertEqual(code, 0, err)
            self.assertEqual(doc["items"], [])
            self.assertEqual([(n["key"], n["locale"]) for n in doc["needs_words"]], [("k", "fr")])
            self.assertTrue(doc["needs_words"][0]["resource"])

    def test_run_that_dropped_nothing_lists_nothing_so_the_card_stays_hidden(self):
        """A run that changed only a plain text gives empty items and needs_words (the card is not drawn)."""
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            project = wp.make_project(tmp, {"other": "Hello"}, {"fr": {"other": "Bonjour"}}, profile="arb")
            hub, backups = tmp / "hub", tmp / "backups"
            name = wp.approve(hub, project)
            commit_value(project, wp.ref("fr"), "other", "fr", "Salut", wp.importer(), run_id="redo-3")
            end_run("redo-3")
            code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(hub), name, "--run", "redo-3",
                                                      "--singular", "--json", "--backup-root", str(backups)])
            doc = json.loads(out)
            self.assertEqual(code, 0, err)
            self.assertEqual((doc["items"], doc["needs_words"]), ([], []))


SINGULAR_EDIT = "Lié avec {count, plural, one{{count} autre fiche} other{{count} autres fiches}}"


if __name__ == "__main__":
    unittest.main()
