"""Tests for hub/l10n: ``t()``, English fallback per key, the missing-key report (WS21 task 1).

Why: R29 makes the hub's own UI the first project it translates, so every
message goes through a catalog. These tests pin the task 1 acceptance:
the French value when present, English when absent, and placeholder
parity enforced by the C2 validators (a damaged French value is never
shown). Catalogs are synthetic, written to a temp folder per test.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub import l10n  # noqa: E402
from hub.l10n import (  # noqa: E402
    MISSING_IN_ENGLISH,
    MISSING_IN_LOCALE,
    MISSING_PARAM,
    ORPHAN,
    REJECTED,
    Localizer,
    MissingKey,
    compare_catalogs,
)

# Synthetic English and French area files shared by the tests below.
EN = {"cli": {"cli.hello": "Hello {name}", "cli.bye": "Goodbye", "cli.count": "{n} files in {folder}",
              "cli.broken": "Saved {count} values"}}
FR = {"cli": {"cli.hello": "Bonjour {name}", "cli.count": "{folder} : {n} fichiers",
              "cli.broken": "{total} valeurs enregistrées", "cli.extra": "En trop"}}


def write_catalogs(root: Path, catalogs: dict[str, dict[str, dict]]) -> Path:
    """Write ``{locale: {area: {key: value}}}`` as area files under *root*; return *root*."""
    for locale, areas in catalogs.items():
        folder = root / locale
        folder.mkdir(parents=True, exist_ok=True)
        for area, entries in areas.items():
            (folder / f"{area}.json").write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    return root


class CatalogCase(unittest.TestCase):
    """Base: a temp catalog root with English and French, removed after each test."""

    def setUp(self):
        """Fresh catalogs per test, so no test sees another's files."""
        self._tmp = tempfile.TemporaryDirectory(prefix="hub_l10n_")
        self.root = write_catalogs(Path(self._tmp.name), {"en": EN, "fr": FR})

    def tearDown(self):
        """Remove the temp catalogs."""
        self._tmp.cleanup()

    def fr(self) -> Localizer:
        """A French localizer that never reads the environment or the OS."""
        return Localizer(self.root, "fr", environ={}, read_os=False)


class LookupTests(CatalogCase):
    """French when present, English per key when absent (task 1 acceptance)."""

    def test_french_value_used_when_present(self):
        """A translated, clean value is shown with its placeholders filled."""
        self.assertEqual(self.fr().t("cli.hello", name="Ada"), "Bonjour Ada")

    def test_reordered_placeholders_are_fine(self):
        """French may reorder placeholders for grammar; parity counts, not order."""
        self.assertEqual(self.fr().t("cli.count", n=3, folder="src"), "src : 3 fichiers")

    def test_english_used_when_key_absent(self):
        """A key without French falls back to English for that key only, and is reported."""
        loc = self.fr()
        self.assertEqual(loc.t("cli.bye"), "Goodbye")
        self.assertEqual(loc.t("cli.hello", name="Ada"), "Bonjour Ada")
        self.assertIn(MissingKey("fr", "cli.bye", MISSING_IN_LOCALE), loc.report.missing)

    def test_key_missing_in_english_shows_key(self):
        """A key English lacks is shown as the key itself (never raises in front of the user)."""
        loc = self.fr()
        self.assertEqual(loc.t("cli.nowhere"), "cli.nowhere")
        self.assertIn(MissingKey("fr", "cli.nowhere", MISSING_IN_ENGLISH), loc.report.missing)

    def test_has_asks_without_reporting(self):
        """has() answers whether English holds a key and records nothing, unlike t() on an absent key."""
        loc = self.fr()
        self.assertTrue(loc.has("cli.hello"))
        self.assertFalse(loc.has("cli.nowhere"))
        self.assertEqual(loc.report.missing, set())

    def test_literal_leaves_placeholders_and_reports_no_missing_parameter(self):
        """literal() gives the sentence as written; t() without parameters would note {name} as missing."""
        loc = self.fr()
        self.assertEqual(loc.literal("cli.hello"), "Bonjour {name}")
        self.assertEqual({m for m in loc.report.missing if m.key == "cli.hello"}, set())

    def test_english_locale(self):
        """English reads English values and reports nothing for known keys."""
        loc = Localizer(self.root, "en", environ={}, read_os=False)
        self.assertEqual(loc.t("cli.hello", name="Ada"), "Hello Ada")
        self.assertEqual(loc.report.missing, set())

    def test_unknown_locale_is_english(self):
        """A locale without a catalog resolves to English."""
        loc = Localizer(self.root, "de", environ={}, read_os=False)
        self.assertEqual(loc.locale, "en")
        self.assertEqual(loc.t("cli.bye"), "Goodbye")

    def test_regional_tag_uses_base_catalog(self):
        """fr-CA has no folder of its own here, so the fr catalog serves it."""
        loc = Localizer(self.root, "fr_CA.UTF-8", environ={}, read_os=False)
        self.assertEqual(loc.locale, "fr")
        self.assertEqual(loc.t("cli.hello", name="Ada"), "Bonjour Ada")


class ParityTests(CatalogCase):
    """Placeholder parity is enforced by the C2 validators, not by a rule of our own."""

    def test_renamed_placeholder_falls_back_to_english(self):
        """French renamed {count} to {total}: hard parity finding, English is shown."""
        loc = self.fr()
        self.assertEqual(loc.t("cli.broken", count=4), "Saved 4 values")
        rejected = [m for m in loc.report.missing if m.reason == REJECTED]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0].key, "cli.broken")
        self.assertIn("parity", rejected[0].detail)

    def test_rejection_is_the_validator_verdict(self):
        """The localizer's verdict matches hub.validate for the same pair (one judge)."""
        from hub.validate import ValidateContext, is_hard_clean, validate
        verdict = is_hard_clean(validate("Saved {count} values", "{total} valeurs enregistrées",
                                         ValidateContext("fr", l10n.localizer.PROFILE)))
        self.assertFalse(verdict)
        self.assertEqual(l10n.hard_findings("Hello {name}", "Bonjour {name}", "fr"), "")

    def test_empty_translation_rejected(self):
        """An empty French value is a hard finding too, so English is shown."""
        write_catalogs(self.root, {"fr": {"cli": {"cli.bye": ""}}})
        loc = self.fr()
        self.assertEqual(loc.t("cli.bye"), "Goodbye")
        self.assertTrue(any(m.key == "cli.bye" and m.reason == REJECTED for m in loc.report.missing))

    def test_repeated_calls_report_once(self):
        """The report is a set and the verdict is cached: ten calls, one entry."""
        loc = self.fr()
        for _ in range(10):
            loc.t("cli.broken", count=1)
        self.assertEqual(len([m for m in loc.report.missing if m.key == "cli.broken"]), 1)


class SubstituteTests(unittest.TestCase):
    """Placeholder filling by name only."""

    def test_missing_param_kept_and_reported(self):
        """A placeholder without a parameter stays visible and is reported as a caller bug."""
        with tempfile.TemporaryDirectory() as tmp:
            root = write_catalogs(Path(tmp), {"en": EN})
            loc = Localizer(root, "en", environ={}, read_os=False)
            self.assertEqual(loc.t("cli.hello"), "Hello {name}")
            self.assertIn(MissingKey("en", "cli.hello", MISSING_PARAM, "name"), loc.report.missing)

    def test_no_format_spec_or_attribute_access(self):
        """Values are not str.format templates: {x.y} and {x!r} are text, not lookups."""
        out, unfilled = l10n.substitute("{a.__class__} {a!r} {a}", {"a": 1})
        self.assertEqual(out, "{a.__class__} {a!r} 1")
        self.assertEqual(unfilled, [])

    def test_placeholders_in_order(self):
        """placeholders() lists names in order with repeats."""
        self.assertEqual(l10n.placeholders("{a} {b} {a}"), ["a", "b", "a"])


class ReportTests(CatalogCase):
    """compare_catalogs: the static missing-key report for one locale."""

    def test_report_lists_missing_rejected_and_orphans(self):
        """Every reason appears with its key; sorted output is stable."""
        report = compare_catalogs("fr", self.root)
        got = {(m.key, m.reason) for m in report.missing}
        self.assertEqual(got, {("cli.bye", MISSING_IN_LOCALE), ("cli.broken", REJECTED),
                               ("cli.extra", ORPHAN)})
        self.assertEqual(report.as_dict(), compare_catalogs("fr", self.root).as_dict())

    def test_locale_without_folder_is_all_missing(self):
        """A language with no catalog yet reports every English key as missing."""
        report = compare_catalogs("de", self.root)
        self.assertEqual({m.key for m in report.missing}, set(EN["cli"]))
        self.assertTrue(all(m.reason == MISSING_IN_LOCALE for m in report.missing))

    def test_english_report_is_empty(self):
        """English compared with itself has nothing missing."""
        self.assertEqual(compare_catalogs("en", self.root).missing, set())


class LayoutTests(CatalogCase):
    """Area files: prefix rule, string values, broken files skipped and reported."""

    def test_wrong_prefix_skipped(self):
        """A key outside its area's prefix is not loaded and is reported."""
        write_catalogs(self.root, {"en": {"report": {"cli.sneaky": "x", "report.ok": "Fine"}}})
        loc = Localizer(self.root, "en", environ={}, read_os=False)
        self.assertEqual(loc.t("report.ok"), "Fine")
        self.assertEqual(loc.t("cli.sneaky"), "cli.sneaky")
        self.assertTrue(any(p.area == "report" and "cli.sneaky" in p.message for p in loc.report.problems))

    def test_non_string_value_skipped(self):
        """A number is not UI text: skipped and reported."""
        write_catalogs(self.root, {"en": {"audit": {"audit.n": 3}}})
        loc = Localizer(self.root, "en", environ={}, read_os=False)
        self.assertEqual(loc.t("audit.n"), "audit.n")
        self.assertTrue(any("not a string" in p.message for p in loc.report.problems))

    def test_broken_file_does_not_stop_other_areas(self):
        """Invalid JSON in one French area: reported, other areas and English still work."""
        (self.root / "fr" / "write.json").write_text("{not json", encoding="utf-8")
        loc = self.fr()
        self.assertEqual(loc.t("cli.hello", name="Ada"), "Bonjour Ada")
        self.assertTrue(any(p.locale == "fr" and p.area == "write" for p in loc.report.problems))
        # Reports carry no absolute paths (C5 rule).
        self.assertFalse(any(str(self.root) in p.message for p in loc.report.problems))

    def test_bom_is_accepted(self):
        """A UTF-8 BOM from a Windows editor does not break the load."""
        (self.root / "fr" / "cli.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(FR["cli"]).encode())
        self.assertEqual(self.fr().t("cli.hello", name="Ada"), "Bonjour Ada")


class DefaultTests(CatalogCase):
    """The module-level t() and configure()."""

    def tearDown(self):
        """Drop the default localizer so other tests build their own."""
        l10n.localizer._default = None
        super().tearDown()

    def test_configure_then_t(self):
        """configure() sets the default the module-level t() uses."""
        l10n.configure(self.root, "fr")
        self.assertEqual(l10n.t("cli.hello", name="Ada"), "Bonjour Ada")
        self.assertIs(l10n.get_localizer(), l10n.localizer._default)

    def test_settings_locale_through_configure(self):
        """The user setting picks the language when no explicit locale is given."""
        loc = l10n.configure(self.root, settings_locale="fr")
        self.assertEqual(loc.locale, "fr")


if __name__ == "__main__":
    unittest.main()
