"""Tests for the language picker contract (WS21 task 3, ruling R29) and "no language list in code".

Why: the language list and the UI language are user settings (C15), so
the screens (WS08 dashboard, WS13 extension) must read them from the
settings view and write them back as C15 change requests, and the UI
choices must come from the catalog folders. The C15 fixture
``fixtures/l10n/settings_shared.json`` carries both fields. A source scan
then pins that no hub module hard-codes a list of languages: the only
literal language collections allowed are the C15 default and the
resolver's script rule.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import ast  # noqa: E402
import datetime  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import keystore, settings  # noqa: E402
from hub.l10n import picker  # noqa: E402
from hub.settings import keys_bridge, paths  # noqa: E402

FIXTURE = _hub_env.fixture_dir("l10n") / "settings_shared.json"
HUB = Path(__file__).resolve().parents[1]
NOW = datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
# A language tag as a literal: two-letter language, optional region or script.
# Three-letter codes are left out on purpose: they collide with ids such as
# "icu" and weekday names, which are not languages.
_LANGUAGE_LITERAL = re.compile(r"^[a-z]{2}(?:-[A-Z]{2}|-[A-Z][a-z]{3}(?:-[A-Z]{2})?)?$")
# The literal language collections allowed in hub code, with why:
# settings/fields.py holds the C15 default ["fr"] (the one place a default
# lives); l10n/resolve.py names "zh" as a script rule, not a language list;
# configcheck/files.py's ("sh", "ps") are source-file families (shell and
# PowerShell quoting rules) that only look like tags; configcheck/rules_locales.py's
# ("tw", "hk", "mo") are the Traditional Chinese regions a detector must test,
# a region rule, not languages offered.
_ALLOWED = {("settings/fields.py", ("fr",)), ("l10n/resolve.py", ("zh",)),
            ("configcheck/files.py", ("sh", "ps")),
            ("configcheck/rules_locales.py", ("tw", "hk", "mo")),
            # WS27 rule tables: which rule file a language uses, which script rows name a Chinese
            # variety, and the two script families detection counts. Rules about a language once
            # chosen, never lists of offered targets. (projconf's old VARIETIES literal moved into
            # varieties.json in task 12, so its entry is gone.)
            ("variants/rules.py", ("pt", "es", "fr", "zh")),
            ("variants/varieties.py", ("zh", "zh-Hant")),
            ("variants/varieties.py", ("zh-CN", "zh-TW")),
            # The two choice ids of the Portuguese variant fix: the answer to one rule, not offered targets.
            ("issues/setting_fixes.py", ("br", "pt")),
            # The "to" key of the busy result's detail dict (the folder a move was headed for): an
            # English word that only matches the two-letter tag shape, not a language list.
            ("engines/llamacpp/relocate.py", ("to",)),
            # The source language "en" the language-list finder always anchors on (and removes from its
            # coverage count): the one fixed language of every project, not an offered target.
            ("write/locale_detect.py", ("en",)),
            # The website's region-free hreflang aliases (en-US also answers "en", pt-BR also answers "pt"):
            # the site generators' documented default and the saropa.com sample config repeating it. They map
            # two tags the site serves to their short forms, they are not a list of offered targets.
            ("site/generators.py", ("en-US", "pt-BR")),
            ("site/page_config.py", ("en-US", "pt-BR"))}
# Packages of per-language rules (CLDR plural forms, scripts, number
# formats): they say how a language behaves once it is chosen, never which
# languages are offered, so they are not a language list.
_RULE_PACKAGES = ("validate/",)


def _catalogs(root: Path, locales: list[str]) -> None:
    """Minimal catalogs: one ``cli.json`` per locale under *root*."""
    for tag in locales:
        (root / tag).mkdir(parents=True)
        (root / tag / "cli.json").write_text(json.dumps({"cli.title": f"title {tag}"}), encoding="utf-8")


class _Hub(unittest.TestCase):
    """A temp hub root, a temp catalog root and a fake key store."""

    def setUp(self):
        """Empty hub root; catalogs for en and fr only."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_l10n_picker_test_")
        self.root = Path(self._tmp.name) / "hub"
        self.catalogs = Path(self._tmp.name) / "locales"
        self.root.mkdir()
        _catalogs(self.catalogs, ["en", "fr"])
        self.store = keystore.KeyStore(keys_bridge.key_file(self.root), protector=keystore.FakeProtector())

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def view(self) -> dict:
        """The C15 view of the temp hub."""
        return settings.view(self.root, key_store=self.store)

    def seed_fixture(self) -> None:
        """Copy the C15 fixture in as the shared settings file."""
        target = paths.shared_file(self.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(FIXTURE, target)


class SettingsFieldTests(_Hub):
    """Both picker fields live in C15 with the WS21 defaults."""

    def test_defaults(self):
        """No settings stored: languages ["fr"], ui_locale null (follow the system)."""
        view = self.view()
        self.assertEqual(view["shared"]["languages"], ["fr"])
        self.assertIsNone(view["ui_locale"])

    def test_fixture_fields_read_through_the_view(self):
        """The C15 fixture's values reach the view unchanged."""
        self.seed_fixture()
        view = self.view()
        self.assertEqual(view["ui_locale"], "fr")
        self.assertEqual(view["shared"]["languages"], ["fr", "de", "pt-BR"])

    def test_picker_change_requests_apply(self):
        """Requests built by the picker are accepted by the settings library."""
        for path, value in ((picker.UI_LOCALE_PATH, "fr"), (picker.LANGUAGES_PATH, ["fr", "es"])):
            with self.subTest(path=path):
                result = settings.apply_change(picker.change_request(path, value, "picker"), self.root,
                                               actor="dashboard", now=NOW)
                self.assertEqual(result.status, settings.APPLIED, result.problems)
        view = self.view()
        self.assertEqual((view["ui_locale"], view["shared"]["languages"]), ("fr", ["fr", "es"]))

    def test_invalid_values_refused(self):
        """English as a target and a non-tag UI locale are refused, nothing written."""
        for path, value in ((picker.LANGUAGES_PATH, ["en"]), (picker.UI_LOCALE_PATH, "French"),
                            (picker.LANGUAGES_PATH, ["fr", "fr"])):
            with self.subTest(path=path, value=value):
                result = settings.apply_change(picker.change_request(path, value), self.root, now=NOW)
                self.assertEqual(result.status, settings.INVALID)
        self.assertFalse(paths.shared_file(self.root).exists())

    def test_change_request_refuses_other_fields(self):
        """The picker edits only its two fields."""
        with self.assertRaises(ValueError):
            picker.change_request("shared.glossary", [])


class PickerDataTests(_Hub):
    """``language_picker`` from a C15 view."""

    def test_choices_are_catalog_folders_english_first(self):
        """A language shows up as a UI choice only once its catalog exists."""
        data = picker.language_picker(self.view(), self.catalogs, read_os=False, environ={})
        self.assertEqual(data["schema"], picker.SCHEMA)
        self.assertEqual(data["ui_locale"]["choices"], ["en", "fr"])
        _catalogs(self.catalogs, ["de"])
        data = picker.language_picker(self.view(), self.catalogs, read_os=False, environ={})
        self.assertEqual(data["ui_locale"]["choices"], ["en", "de", "fr"])

    def test_null_follows_the_system_when_a_catalog_exists(self):
        """ui_locale null with a French OS: French; with a German OS (no catalog): English."""
        view = self.view()
        fr = picker.language_picker(view, self.catalogs, environ={}, system_locale="fr_FR.UTF-8")
        self.assertTrue(fr["ui_locale"]["follows_system"])
        self.assertEqual(fr["ui_locale"]["effective"], "fr")
        de = picker.language_picker(view, self.catalogs, environ={}, system_locale="de_DE.UTF-8")
        self.assertEqual(de["ui_locale"]["effective"], "en")

    def test_setting_wins_over_the_system(self):
        """A stored ui_locale beats the OS locale."""
        self.seed_fixture()
        data = picker.language_picker(self.view(), self.catalogs, environ={}, system_locale="de_DE")
        self.assertFalse(data["ui_locale"]["follows_system"])
        self.assertEqual(data["ui_locale"]["effective"], "fr")
        self.assertEqual(data["languages"], {"path": "shared.languages", "setting": ["fr", "de", "pt-BR"]})


class NoLanguageListInCodeTests(unittest.TestCase):
    """Languages come from settings and catalog folders, never from a literal list in hub code."""

    def test_no_literal_language_collections(self):
        """Every list, tuple, set or dict-key literal of language tags is an allowed one."""
        found = []
        for path in sorted(HUB.rglob("*.py")):
            rel = path.relative_to(HUB).as_posix()
            # Tests and their fixtures name languages on purpose.
            if "tests" in path.relative_to(HUB).parts or rel.startswith(_RULE_PACKAGES):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                values = _literal_strings(node)
                if values and all(_LANGUAGE_LITERAL.match(v) for v in values) \
                        and (rel, tuple(values)) not in _ALLOWED:
                    found.append(f"{rel}:{node.lineno}: {values}")
        self.assertEqual(found, [], "languages belong in settings (C15), not in code")

    def test_scan_catches_a_language_list(self):
        """The scan itself flags a literal target list (guards the guard)."""
        tree = ast.parse("TARGETS = ['de', 'fr', 'pt-BR']\nWEEK = ('mon', 'tue')\n")
        hits = [v for n in ast.walk(tree) if (v := _literal_strings(n))
                and all(_LANGUAGE_LITERAL.match(s) for s in v)]
        self.assertEqual(hits, [["de", "fr", "pt-BR"]])


def _literal_strings(node: ast.AST) -> list[str] | None:
    """The strings of a list, tuple, set or dict-key literal made only of strings, else None."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        items = node.elts
    elif isinstance(node, ast.Dict):
        items = node.keys
    else:
        return None
    # An empty literal or one mixing in other values is not a language list.
    if not items or not all(isinstance(i, ast.Constant) and isinstance(i.value, str) for i in items):
        return None
    return [i.value for i in items]


if __name__ == "__main__":
    unittest.main()
