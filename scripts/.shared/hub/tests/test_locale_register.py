"""Registering new languages in a project's own locale lists (contacts bug: locales not registered in the lists).

Pins: each list format gets the language in the right place with the file's own layout; a second pass changes
nothing (idempotent, no backup); a new language joins the secondary table, never the primary one; a format the tool cannot read refuses that language
whole (no file touched) and names the file; one Undo puts every file back byte for byte. Temp folders only: no
model, no engine, no owner go-ahead.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.project_config import ConfigError, parse  # noqa: E402
from hub.write import file_undo, locale_register as lr  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402
from hub.write.duplicate_keys import Policy  # noqa: E402

PY = '''"""Config."""
PRIMARY_LANGUAGES: dict[str, str] = {
    "de": "German",
    # a comment with a bracket ]
    "zh": "Chinese (Simplified)",
}

SECONDARY_LANGUAGES: dict[str, str] = {
    "ar": "Arabic",
    "sw": "Swahili",
}
'''
DART = """const List<Locale> saropaSupportedLocales = <Locale>[
  Locale('de'),
  Locale('en'),
  Locale('en', 'AU'),
  Locale('es'),
  Locale('fil'),
  Locale('zh'),
];
"""
ANDROID = """<locale-config xmlns:android="http://schemas.android.com/apk/res/android">
    <locale android:name="de" />
    <locale android:name="en" />
</locale-config>
"""
PLIST = """<dict>
\t<key>CFBundleLocalizations</key>
\t<array>
\t\t<string>de</string>
\t\t<string>en</string>
\t</array>
</dict>
"""
GRADLE = """androidResources {
  localeFilters += [
    'de', 'en',
    'iw', 'in'
  ]
}
"""
ENTRIES = [
    {"file": "cfg.py", "format": "py_dict", "name": "PRIMARY_LANGUAGES", "tier": "primary"},
    {"file": "cfg.py", "format": "py_dict", "name": "SECONDARY_LANGUAGES", "tier": "secondary"},
    {"file": "l.dart", "format": "dart_locale_list", "name": "saropaSupportedLocales"},
    {"file": "locales_config.xml", "format": "android_locale_config"},
    {"file": "Info.plist", "format": "ios_localizations"},
    {"file": "build.gradle", "format": "quoted_list", "name": "localeFilters"},
]
FILES = {"cfg.py": PY, "l.dart": DART, "locales_config.xml": ANDROID, "Info.plist": PLIST, "build.gradle": GRADLE}


def make(tmp: Path, entries=ENTRIES, files=FILES) -> ProjectRef:
    """A project with one ARB resource and the given list files, its config naming them."""
    root = tmp / "proj"
    (root / "lib/l10n").mkdir(parents=True)
    (root / "lib/l10n/app_en.arb").write_text('{"a": "x"}', encoding="utf-8")
    for name, text in files.items():
        # newline="" keeps the text byte for byte (tabs and line endings).
        with open(root / name, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    cfg = {"schema": "project-config.v1", "name": "proj", "locales": ["de", "bg", "fi"],
           "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                          "pattern": "lib/l10n/app_{file_tag}.arb"}], "locale_lists": entries}
    (root / ".saropa/translate").mkdir(parents=True)
    (root / ".saropa/translate/config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return ProjectRef.load(root, "proj", backup_root=tmp / "backups")


class Register(unittest.TestCase):
    """Registration into every format."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = make(self.tmp)
        self.root = Path(self.project.root)

    def read(self, name: str) -> str:
        """A project file's text with its line endings kept."""
        return (self.root / name).read_bytes().decode("utf-8")

    def test_every_format_gets_the_language(self):
        """bg lands in the secondary table, the Dart list (sorted), the XML, the plist and the Gradle list."""
        result = lr.apply(self.project, self.tmp / "backups", ["bg"])
        self.assertEqual(result.added, ("bg",))
        self.assertIn('    "bg": "Bulgarian",\n}', self.read("cfg.py"))
        # Primary table untouched by a secondary language.
        self.assertNotIn('"bg"', self.read("cfg.py").split("SECONDARY_LANGUAGES")[0])
        self.assertIn("  Locale('bg'),\n  Locale('de'),", self.read("l.dart"))
        self.assertIn('    <locale android:name="bg" />\n</locale-config>', self.read("locales_config.xml"))
        self.assertIn("\t\t<string>bg</string>\n\t</array>", self.read("Info.plist"))
        self.assertIn("'bg',\n  ]", self.read("build.gradle"))

    def test_new_language_never_goes_into_the_primary_table(self):
        """Owner ruling: no per-language tier; every new language joins the secondary table, never the primary one."""
        lr.apply(self.project, self.tmp / "backups", ["fi"])
        head, tail = self.read("cfg.py").split("SECONDARY_LANGUAGES")
        self.assertNotIn('"fi"', head)
        self.assertIn('"fi": "Finnish"', tail)

    def test_second_pass_changes_nothing(self):
        """Idempotent: nothing to add writes no file and keeps no backup."""
        lr.apply(self.project, self.tmp / "backups", ["bg", "fi"])
        before = {n: self.read(n) for n in FILES}
        again = lr.apply(self.project, self.tmp / "backups", ["bg", "fi"])
        self.assertIsNone(again)
        self.assertEqual(before, {n: self.read(n) for n in FILES})

    def test_english_is_never_registered(self):
        """The source language and its variants are not targets."""
        self.assertIsNone(lr.apply(self.project, self.tmp / "backups", ["en", "en-GB"]))

    def test_undo_restores_every_file(self):
        """One Undo of the one backup run puts every list back byte for byte."""
        before = {n: (self.root / n).read_bytes() for n in FILES}
        result = lr.apply(self.project, self.tmp / "backups", ["bg", "fi"])
        self.assertTrue(result.backup_run)
        done = file_undo.undo(self.tmp / "backups", "proj", self.root, result.backup_run, apply=True)
        self.assertFalse(done.refused if hasattr(done, "refused") else False)
        self.assertEqual(before, {n: (self.root / n).read_bytes() for n in FILES})

    def test_crlf_files_keep_their_line_endings(self):
        """An added line uses the file's own ending."""
        crlf = {**FILES, "l.dart": DART.replace("\n", "\r\n")}
        project = make(self.tmp / "crlf", files=crlf) if (self.tmp / "crlf").mkdir() is None else None
        lr.apply(project, self.tmp / "backups", ["bg"])
        text = (Path(project.root) / "l.dart").read_bytes().decode("utf-8")
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertIn("Locale('bg'),\r\n", text)


class NativeNames(unittest.TestCase):
    """A table that holds native names gets native names; one that holds English names keeps getting English ones."""

    ENTRY = lr.LocaleListFile("cfg.py", "py_dict", "NAMES")

    def test_a_native_table_gets_native_names(self):
        """Existing entries in their own script: the new language is written in its own script too."""
        text = 'NAMES = {\n    "de": "Deutsch",\n    "fr": "Fran\u00e7ais",\n    "ja": "\u65e5\u672c\u8a9e",\n}\n'
        out = lr._py_dict_add(text, self.ENTRY, ["bg", "fi"])
        self.assertIn('"bg": "\u0411\u044a\u043b\u0433\u0430\u0440\u0441\u043a\u0438",', out)
        self.assertIn('"fi": "Suomi",', out)

    def test_an_english_table_keeps_english_names(self):
        """Existing entries in English: the new language is written in English, as before."""
        text = 'NAMES = {\n    "de": "German",\n    "fr": "French",\n}\n'
        out = lr._py_dict_add(text, self.ENTRY, ["bg"])
        self.assertIn('"bg": "Bulgarian",', out)

    def test_no_evidence_means_english(self):
        """An empty table has nothing to copy the style from; English is what the tool always wrote."""
        out = lr._py_dict_add("NAMES = {\n}\n", self.ENTRY, ["fi"])
        self.assertIn('"fi": "Finnish",', out)

    def test_a_region_without_a_native_row_falls_back_to_its_language(self):
        """The registry names pt-PT natively; an unknown region reads as its language."""
        from hub.validate import endonyms  # noqa: PLC0415
        self.assertEqual(endonyms.native_name("pt-PT"), "Portugu\u00eas (Portugal)")
        self.assertEqual(endonyms.native_name("de-AT"), "Deutsch")
        self.assertIsNone(endonyms.native_name("xx"))


class Refuse(unittest.TestCase):
    """A list the tool cannot read refuses the language whole."""

    def test_unrecognized_list_refuses_and_writes_nothing(self):
        """A missing dictionary refuses bg and leaves every other list unedited, naming the file."""
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            entries = [ENTRIES[2], {"file": "cfg.py", "format": "py_dict", "name": "NOPE"}]
            project = make(tmp, entries=entries)
            before = (Path(project.root) / "l.dart").read_bytes()
            result = lr.apply(project, tmp / "backups", ["bg"])
            self.assertEqual([(r.locale, r.file, r.code) for r in result.refused], [("bg", "cfg.py", lr.NOT_RECOGNIZED)])
            self.assertEqual(result.files, ())
            self.assertEqual((Path(project.root) / "l.dart").read_bytes(), before)

    def test_missing_file_holds_nothing_back(self):
        """A settings entry whose file was deleted rejects nothing, so the language is translated."""
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            project = make(tmp, entries=[{"file": "gone.xml", "format": "android_locale_config"}])
            self.assertIsNone(lr.apply(project, tmp / "backups", ["bg"]))

    def test_dart_region_and_script_tags_are_written(self):
        """Brazilian Portuguese and Traditional Chinese join the Dart list; a second pass finds them there."""
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            project = make(tmp, entries=[ENTRIES[2]])
            tags = ["pt-BR", "zh-Hant", "zh-Hant-TW"]
            self.assertEqual(lr.apply(project, tmp / "backups", tags).added, tuple(tags))
            text = (Path(project.root) / "l.dart").read_text(encoding="utf-8")
            self.assertIn("  Locale('pt', 'BR'),\n  Locale('zh'),", text)
            self.assertIn("  Locale.fromSubtags(languageCode: 'zh', scriptCode: 'Hant'),\n", text)
            self.assertIn("scriptCode: 'Hant', countryCode: 'TW'),\n", text)
            self.assertIsNone(lr.apply(project, tmp / "backups", tags))

    def test_read_only_policy_writes_nothing(self):
        """Changes not allowed: nothing is written; a refusal is still reported."""
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            project = make(tmp)
            before = (Path(project.root) / "l.dart").read_bytes()
            lr.settle(project, Policy(False, True, project.backup_root), ["bg"])
            self.assertEqual((Path(project.root) / "l.dart").read_bytes(), before)


class Schema(unittest.TestCase):
    """The ``locale_lists`` config block is validated strictly."""

    BASE = {"schema": "project-config.v1", "name": "p", "locales": ["de"],
            "resources": [{"name": "a", "adapter": "arb", "source": "l/app_en.arb", "pattern": "l/app_{file_tag}.arb"}]}

    def test_bad_entries_refused(self):
        """An unknown format, a path outside the project and an unknown key are all refused together."""
        data = {**self.BASE, "locale_lists": [{"file": "../x.py", "format": "nope", "bogus": 1, "tier": "third"}]}
        with self.assertRaises(ConfigError) as ctx:
            parse(data, "p")
        text = str(ctx.exception)
        for part in ("format", "inside the project", "bogus", "tier"):
            self.assertIn(part, text)

    def test_valid_entry_kept(self):
        """A valid explicit entry is kept with its tier (an optional override; detection normally supplies the entries)."""
        config = parse({**self.BASE, "locale_lists": [{"file": "c.py", "format": "py_dict", "name": "P", "tier": "primary"}]}, "p")
        self.assertEqual(config.locale_lists[0].tier, "primary")


if __name__ == "__main__":
    unittest.main()
