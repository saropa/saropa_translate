"""``zero``, ``one`` and ``two`` plural forms that write their number as a digit.

Why: Flutter shows French "one" for 0 and Russian "one" for 21, so
``one{1 fichier}`` reads wrong there while no "=1" is involved. The check,
the repair, the request plan, the English pairing and "It's Fine" are pinned
here. Temp folders only; no model runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import audit, cli, progress, project_config  # noqa: E402
from hub.audit import levels  # noqa: E402
from hub.health import labels  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory._jsonl import StoreReadError  # noqa: E402
from hub.progress import history  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.repair import engine, fixes, kinds  # noqa: E402
from hub.settings import paths  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402
from hub.write.plural_forms import cut, extra_ranges  # noqa: E402

CHECK = "icu.exact_form_shared"
EN = "{n, plural, =1{1 file} other{{n} files}}"


def hard(english, value, locale):
    """Hard check ids of one ARB value."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale=locale, profile="arb"))
            if f.severity == "hard"]


class CheckTests(unittest.TestCase):
    """Which keyword texts are flagged."""

    def test_literal_number_where_the_keyword_serves_more_counts(self):
        """French and Portuguese "one" serve 0, Russian "one" serves 21; digits of any script count."""
        for locale, value in (("fr", "{n, plural, one{1 fichier} other{{n} fichiers}}"),
                              ("pt", "{n, plural, one{De volta em 1 minuto} other{{n} minutos}}"),
                              ("bn", "{n, plural, one{১ ফাইল} other{{n} ফাইল}}"),
                              ("ru", "{n, plural, one{1 файл} few{{n} файла} many{{n} файлов} other{{n} файла}}")):
            self.assertIn(CHECK, hard(EN, value, locale), (locale, value))

    def test_not_flagged_where_it_reads_right_or_cannot_be_judged(self):
        """Own number only, a placeholder present, no digit, a suffixed digit, or an unknown language."""
        for locale, value in (("de", "{n, plural, one{1 Datei} other{{n} Dateien}}"),
                              ("fr", "{n, plural, =0{rien} one{1 fichier} other{{n} fichiers}}"),
                              ("fr", "{n, plural, one{{n} fichier sur 1} other{{n} fichiers}}"),
                              ("fr", "{n, plural, one{un fichier} other{{n} fichiers}}"),
                              ("fr", "{n, plural, one{1er fichier} other{{n} fichiers}}"),
                              # Plural wording under "one": grammar, which no rule here judges.
                              ("fr", "{n, plural, one{{n} fichiers} other{{n} fichiers}}"),
                              ("xx", "{n, plural, one{1 file} other{{n} files}}")):
            self.assertNotIn(CHECK, hard(EN, value, locale), (locale, value))

    def test_english_literal_one_can_be_translated_with_the_count(self):
        """English "one{1 file}" is paired with "other" where the translation must write the count."""
        english = "{n, plural, one{1 file} other{{n} files}}"
        self.assertEqual(hard(english, "{n, plural, one{{n} fichier} other{{n} fichiers}}", "fr"), [])
        self.assertIn(CHECK, hard(english, "{n, plural, one{1 fichier} other{{n} fichiers}}", "fr"))
        # German "one" is 1 alone: the literal stays right there.
        self.assertEqual(hard(english, "{n, plural, one{1 Datei} other{{n} Dateien}}", "de"), [])

    def test_request_asks_from_other_where_the_english_one_is_literal(self):
        """The unit sent for French "one" is English "other", so no literal "1" is asked for; German keeps "one"."""
        english = "{n, plural, one{1 file} other{{n} files}}"

        def sources(locale):
            level = units.plan(parse(english, "arb"), locale).blocks[0].branches[0].level
            return "".join(item.text for item in level.unit.items)

        self.assertNotIn("1", sources("fr"))
        self.assertIn("1", sources("de"))


class FixTests(unittest.TestCase):
    """The rule repair and the doubled-form fix."""

    def test_repair_puts_the_count_in_place_of_the_digit(self):
        """Fix by rule rewrites only the digit."""
        ctx = ValidateContext(locale="fr", profile="arb")
        after = fixes.plural_fix(EN, "{n, plural, one{1 fichier} other{{n} fichiers}}", ctx).after
        self.assertEqual(after, "{n, plural, one{{n} fichier} other{{n} fichiers}}")

    def test_repair_refuses_where_the_count_is_already_outside(self):
        """A second count is never written; a person edits the words."""
        value = "{n} {n, plural, one{(1 fichier)} other{fichiers}}"
        with self.assertRaises(fixes.NoFix):
            fixes.plural_fix("{n} {n, plural, =1{file} other{files}}", value,
                             ValidateContext(locale="fr", profile="arb"))

    def test_identical_pair_is_still_cut(self):
        """Removing an "=1" identical to "one" changes no shown text, so the new finding does not block it."""
        value = "{n, plural, =1{1 файл} one{1 файл} few{{n} файла} many{{n} файлов} other{{n} файла}}"
        ranges = extra_ranges(value, "ru")
        self.assertEqual(cut(value, ranges), "{n, plural, one{1 файл} few{{n} файла} many{{n} файлов} other{{n} файла}}")


class AcceptedTests(unittest.TestCase):
    """A text kept on purpose with "It's Fine" is silent in the audit and the level list."""

    def test_accepted_text_is_not_flagged_until_it_changes(self):
        """The French digit-less "=1" is flagged, then accepted, then flagged again after an edit."""
        value = "{n, plural, =1{une pause} other{{n} pauses}}"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "lib" / "l10n"
            folder.mkdir(parents=True)
            (folder / "app_en.arb").write_text(json.dumps({"k": EN}), encoding="utf-8")
            target = folder / "app_fr.arb"
            target.write_text(json.dumps({"k": value}), encoding="utf-8")
            (root / ".saropa/translate").mkdir(parents=True)
            (root / ".saropa/translate" / "config.yaml").write_text(json.dumps({
                "schema": "project-config.v1", "name": "demo", "locales": ["fr"],
                "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                               "pattern": "lib/l10n/app_{file_tag}.arb"}]}),
                encoding="utf-8")
            config = project_config.load(root, "demo", fallback=None)

            def seen():
                block = audit.audit_project(root, config)
                listed = [c for row in levels.collect(root, config) for c in row.findings]
                return [f["check_id"] for f in block["findings"]], listed

            self.assertIn(CHECK, seen()[0])
            self.assertIn(CHECK, seen()[1])
            labels.dismissal_store(root, paths.hub_root()).accept_many(
                [(StringId("lib/l10n/app_fr.arb", "k", "fr"), value)], CHECK, "never zero", "owner")
            self.assertNotIn(CHECK, seen()[0])
            self.assertNotIn(CHECK, seen()[1])
            target.write_text(json.dumps({"k": value.replace("une", "une petite")}), encoding="utf-8")
            self.assertIn(CHECK, seen()[0])


KEY_FILE = "lib/l10n/app_fr.arb"


def arb_project(root, locale, value):
    """A one-text ARB project named "demo" under *root*; returns its config."""
    folder = root / "lib" / "l10n"
    folder.mkdir(parents=True)
    (folder / "app_en.arb").write_text(json.dumps({"k": EN}), encoding="utf-8")
    (folder / f"app_{locale}.arb").write_text(json.dumps({"k": value}), encoding="utf-8")
    (root / ".saropa/translate").mkdir(parents=True)
    (root / ".saropa/translate" / "config.yaml").write_text(json.dumps({
        "schema": "project-config.v1", "name": "demo", "locales": [locale],
        "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                       "pattern": "lib/l10n/app_{file_tag}.arb"}]}),
        encoding="utf-8")
    return project_config.load(root, "demo", fallback=None)


class _Temp(unittest.TestCase):
    """A temp folder holding a project and a hub folder that is not the default one."""

    def setUp(self):
        """Make both folders."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "demo"
        self.root.mkdir()
        self.hub = Path(tmp.name) / "hub"
        self.hub.mkdir()


class HubFolderTests(_Temp):
    """A read-only project's acceptances are read from the hub folder in use, not the default one."""

    def test_levels_and_history_honor_the_given_hub_folder(self):
        """Accepted in another hub folder: silent in the level list and the recorded progress point."""
        value = "{n, plural, =1{une pause} other{{n} pauses}}"
        config = arb_project(self.root, "fr", value)
        # Read-only is what sends acceptances to the hub folder; saropa_lints itself is never touched.
        with mock.patch.object(labels, "is_protected_project", return_value=True):
            labels.dismissal_store(self.root, self.hub).accept_many(
                [(StringId(KEY_FILE, "k", "fr"), value)], CHECK, "never zero", "owner")
            listed = [c for row in levels.collect(self.root, config, hub=self.hub) for c in row.findings]
            self.assertNotIn(CHECK, listed)
            self.assertIsNone(progress.record_audit(self.hub, self.root, "demo", progress.AUDIT))
        point = history.read_history(self.hub, "demo")[-1]["locales"]["fr"]
        self.assertEqual((point["hard"], point["review"]["failed"]), (0, 0))


class DamagedStoreTests(_Temp):
    """A damaged protected.jsonl is worded like any unreadable file."""

    def setUp(self):
        """A flagged text (so the store is read), a cut-off store line and a registry."""
        super().setUp()
        self.config = arb_project(self.root, "fr", "{n, plural, =1{une pause} other{{n} pauses}}")
        (self.root / ".saropa/translate" / "protected.jsonl").write_text("{", encoding="utf-8")
        (self.hub / "registry.json").write_text(json.dumps(
            {"schema": "registry.v1", "projects": {"demo": {"path": str(self.root)}}}), encoding="utf-8")

    def test_audit_and_list_raise_audit_error(self):
        """The library raises the error its callers word, with the store error as its cause."""
        for read in (audit.audit_project, levels.collect):
            with self.assertRaises(audit.AuditError) as caught:
                read(self.root, self.config)
            self.assertIsInstance(caught.exception.__cause__, StoreReadError)

    def test_audit_and_scan_commands_fail_with_a_message(self):
        """Exit 1 and the file named; no exception escapes."""
        for argv in (["audit", "demo"], ["scan", "--project", "demo"]):
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *argv])
            self.assertEqual(code, 1, (argv, err.getvalue()))
            self.assertIn("protected.jsonl", err.getvalue())

    def test_repair_scan_stops(self):
        """The repair never guesses that nothing was accepted."""
        with self.assertRaises(engine.ScanError):
            engine.scan(ProjectRef("demo", self.root, self.config), hub=self.hub)


class AcceptedRepairTests(_Temp):
    """Fix by rule leaves forms accepted with "It's Fine" alone."""

    def scan(self, locale, value, accept):
        """The repair rows of a one-text project, after accepting the check when *accept*."""
        config = arb_project(self.root, locale, value)
        if accept:
            labels.dismissal_store(self.root, self.hub).accept_many(
                [(StringId(f"lib/l10n/app_{locale}.arb", "k", locale), value)], CHECK, "kept", "owner")
        return engine.scan(ProjectRef("demo", self.root, config), hub=self.hub)

    def test_accepted_only_finding_gives_no_row(self):
        """Nothing is left of the plural problem."""
        rows = self.scan("fr", "{n, plural, =1{1 fichier} other{{n} fichiers}}", True)
        self.assertEqual([r for r in rows if CHECK in r.checks or r.kind == kinds.PLURAL], [])

    def test_without_acceptance_the_repair_is_offered(self):
        """The control case: the same text unaccepted is rewritten."""
        plan = engine.plan(self.scan("fr", "{n, plural, =1{1 fichier} other{{n} fichiers}}", False))
        self.assertEqual([r.fix.after for r in plan.repairs], ["{n, plural, one{{n} fichier} other{{n} fichiers}}"])

    def test_other_plural_finding_does_not_rewrite_the_accepted_form(self):
        """Missing forms keep the row; no offered repair touches the accepted "=1"."""
        value = "{n, plural, =1{1 файл} other{{n}}}"
        rows = self.scan("ru", value, True)
        self.assertEqual([(sorted(r.checks), r.keep_shared) for r in rows], [(["icu.categories"], True)])
        after = fixes.plural_fix(EN, value, rows[0].ctx, keep_shared=True).after
        self.assertIn("=1{1 файл}", after)
        plan = engine.plan(rows)
        # The new value would need its own "It's Fine", so it is not offered at all.
        self.assertEqual((plan.repairs, [s["reason_key"] for s in plan.skipped]), ([], [fixes.STILL_BROKEN]))


if __name__ == "__main__":
    unittest.main()
