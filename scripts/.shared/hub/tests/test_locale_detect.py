"""Finding a project's own language lists from its files (no ``locale_lists`` written by hand).

Pins: a contacts-shaped project (PRIMARY/SECONDARY Python tables next to a derived union, a Dart list beside a
generated one, Android, two iOS-style plists, a Gradle filter) is found whole and a new language lands in the
secondary table and every platform list, never the primary table or generated code; a project that names no
list is left alone; an ambiguous project (two Python tables, a table built from others, a filter the tool
cannot read) refuses with the file to edit and writes nothing, and ends the refusal once a person has added the
language by hand; an explicit ``locale_lists`` block still overrides detection; the project check says plainly
what will happen. Temp folders copy the SHAPES of the real project; no real project and no real cache is read.
No model, no engine, no owner go-ahead.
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

from hub.health import setupchecks  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.write import locale_detect as ld, locale_register as lr  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402

# The shipped languages of the contacts-shaped project (English variants live only in the platform lists).
SHIPPED = ["ar", "bn", "de", "es", "fa", "fil", "fr", "he", "hi", "id", "it", "ja", "ko", "pl", "pt", "ru", "sw",
           "th", "tr", "uk", "ur", "vi", "zh"]
NEW = ["bg", "fi"]

CONFIG_PY = '''"""Setup config."""
PRIMARY_LANGUAGES: dict[str, str] = {
    "de": "German",
    "es": "Spanish",
    # The shipped pt pack is Brazilian.
    "pt": "Brazilian Portuguese",
    "fr": "French",
    "hi": "Hindi",
    "id": "Indonesian",
    "ja": "Japanese",
    "tr": "Turkish",
    "it": "Italian",
    "ko": "Korean",
    "zh": "Chinese (Simplified)",
    "ru": "Russian",
    "vi": "Vietnamese",
}

SECONDARY_LANGUAGES: dict[str, str] = {
    "ar": "Arabic",
    "fa": "Persian (Farsi)",
    "he": "Hebrew",
    "ur": "Urdu",
    "pl": "Polish",
    "th": "Thai",
    "bn": "Bengali",
    "uk": "Ukrainian",
    "fil": "Filipino",
    "sw": "Swahili",
}

# Union: built from the two tables, so it holds no entries of its own.
TARGET_LANGUAGES: dict[str, str] = {**PRIMARY_LANGUAGES, **SECONDARY_LANGUAGES}
SECONDARY_LANGUAGE_CODES: frozenset[str] = frozenset(SECONDARY_LANGUAGES.keys())
'''

DART = """import 'package:material_ui/material_ui.dart';

/// Every Locale the app exposes.
const List<Locale> saropaSupportedLocales = <Locale>[
""" + "".join(f"  Locale('{c}'),\n" for c in ["ar", "bn", "de", "en"]) + """  Locale('en', 'AU'),
""" + "".join(f"  Locale('{c}'),\n" for c in ["es", "fa", "fil", "fr", "he", "hi", "id", "it", "ja", "ko", "pl",
                                                "pt", "ru", "sw", "th", "tr", "uk", "ur", "vi", "zh"]) + "];\n"

# gen-l10n's own file: holds the same locales but is rewritten by tooling, so it is never a list to edit.
GENERATED_DART = """// ignore_for_file: type=lint
// GENERATED CODE - DO NOT MODIFY BY HAND
abstract class AppLocalizations {
  static const List<Locale> supportedLocales = <Locale>[
    Locale('ar'),
    Locale('bn'),
    Locale('de'),
    Locale('es'),
    Locale('fr'),
  ];
}
"""

ANDROID = '<locale-config xmlns:android="http://schemas.android.com/apk/res/android">\n' + "".join(
    f'    <locale android:name="{c}" />\n' for c in ["ar", "bn", "de", "en", "en-AU", "es", "fa", "fil", "fr"]) + "</locale-config>\n"

PLIST = "<dict>\n\t<key>CFBundleLocalizations</key>\n\t<array>\n" + "".join(
    f"\t\t<string>{c}</string>\n" for c in ["ar", "bn", "de", "en", "es", "fa", "fil", "fr"]) + "\t</array>\n</dict>\n"

GRADLE = """android {
  androidResources {
    localeFilters += [
      'ar', 'bn', 'de', 'en', 'es', 'fa', 'fil', 'fr',
      'iw', 'in', 'tl'
    ]
  }
}
"""

CONTACTS_FILES = {
    "scripts/.shared/l10n/setup/config.py": CONFIG_PY,
    "lib/l10n/saropa_supported_locales.dart": DART,
    "lib/l10n/app_localizations.dart": GENERATED_DART,
    "android/app/src/main/res/xml/locales_config.xml": ANDROID,
    "ios/Runner/Info.plist": PLIST,
    "macos/Runner/Info.plist": PLIST,
    "android/app/build.gradle": GRADLE,
    # A build copy of the config: the walk never enters build folders, so it is never a second table.
    "build/copy/config.py": CONFIG_PY,
}


def make(tmp: Path, files: dict[str, str], locales: list[str] | None = None, extra: dict | None = None) -> ProjectRef:
    """A project with one ARB resource, the given files and NO ``locale_lists`` (unless *extra* adds one)."""
    root = tmp / "proj"
    (root / "lib/l10n").mkdir(parents=True, exist_ok=True)
    (root / "lib/l10n/app_en.arb").write_text('{"a": "x"}', encoding="utf-8")
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # newline="" keeps the text byte for byte.
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    cfg = {"schema": "project-config.v1", "name": "proj", "locales": locales or SHIPPED + NEW,
           "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                          "pattern": "lib/l10n/app_{file_tag}.arb"}], **(extra or {})}
    (root / ".saropa/translate").mkdir(parents=True, exist_ok=True)
    (root / ".saropa/translate/config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return ProjectRef.load(root, "proj", backup_root=tmp / "backups")


class Base(unittest.TestCase):
    """A temp folder per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def read(self, project: ProjectRef, name: str) -> str:
        """A project file's text, bytes kept."""
        return (Path(project.root) / name).read_bytes().decode("utf-8")


class ContactsShaped(Base):
    """The real project's layout, copied as shapes."""

    def setUp(self):
        super().setUp()
        self.project = make(self.tmp, CONTACTS_FILES)

    def test_every_list_is_found_with_its_format(self):
        """Both Python tables, the hand-kept Dart list, the Android list, both plists and the Gradle filter."""
        found = ld.lists_of(self.project)
        self.assertEqual(found.state, ld.FOUND)
        self.assertTrue(found.usable)
        got = sorted((e.file, e.format, e.name, e.tier) for e in found.entries)
        self.assertEqual(got, sorted([
            ("scripts/.shared/l10n/setup/config.py", "py_dict", "PRIMARY_LANGUAGES", "primary"),
            ("scripts/.shared/l10n/setup/config.py", "py_dict", "SECONDARY_LANGUAGES", "secondary"),
            ("lib/l10n/saropa_supported_locales.dart", "dart_locale_list", "saropaSupportedLocales", ""),
            ("android/app/src/main/res/xml/locales_config.xml", "android_locale_config", "", ""),
            ("ios/Runner/Info.plist", "ios_localizations", "", ""),
            ("macos/Runner/Info.plist", "ios_localizations", "", ""),
            ("android/app/build.gradle", "quoted_list", "localeFilters", ""),
        ]))

    def test_new_languages_join_the_secondary_table_and_every_platform_list(self):
        """bg and fi: secondary table, Dart, Android, both plists, Gradle; never the primary table or generated code."""
        generated = self.read(self.project, "lib/l10n/app_localizations.dart")
        result = lr.apply(self.project, self.tmp / "backups", NEW)
        self.assertEqual(sorted(result.added), NEW)
        self.assertEqual(result.refused, ())
        py = self.read(self.project, "scripts/.shared/l10n/setup/config.py")
        head, tail = py.split("SECONDARY_LANGUAGES: dict")
        self.assertNotIn('"bg"', head)
        self.assertIn('"bg": "Bulgarian"', tail)
        self.assertIn('"fi": "Finnish"', tail)
        self.assertIn("Locale('bg'),\n  Locale('bn'),", self.read(self.project, "lib/l10n/saropa_supported_locales.dart"))
        self.assertIn('<locale android:name="bg" />', self.read(self.project, "android/app/src/main/res/xml/locales_config.xml"))
        for plist in ("ios/Runner/Info.plist", "macos/Runner/Info.plist"):
            self.assertIn("<string>bg</string>", self.read(self.project, plist))
        self.assertIn("'bg'", self.read(self.project, "android/app/build.gradle"))
        # Generated code and the derived union are never edited; the build copy is never walked.
        self.assertEqual(self.read(self.project, "lib/l10n/app_localizations.dart"), generated)
        self.assertEqual(self.read(self.project, "build/copy/config.py"), CONFIG_PY)

    def test_a_second_pass_changes_nothing(self):
        """Idempotent: the detected lists already name the languages."""
        lr.apply(self.project, self.tmp / "backups", NEW)
        self.assertIsNone(lr.apply(self.project, self.tmp / "backups", NEW))

    def test_the_project_check_says_new_languages_are_added_automatically(self):
        """The check's field reads plainly, names the files, and makes no warning note."""
        configure(locale="en")
        said = setupchecks.language_lists(Path(self.project.root), self.project.config)
        self.assertEqual(said["state"], ld.FOUND)
        self.assertIn("added to your language lists automatically", said["text"])
        self.assertIn("lib/l10n/saropa_supported_locales.dart", said["files"])
        notes = setupchecks.notes(Path(self.project.root), self.project.config, [])
        self.assertEqual([n for n in notes if n["rule_id"] == setupchecks.RULE_LISTS_UNCLEAR], [])


class NoLists(Base):
    """A project that names its languages in no list the tool knows."""

    def test_nothing_is_found_and_nothing_is_written(self):
        """No list: state none, no refusal, no backup."""
        project = make(self.tmp, {"README.md": "hello", "src/a.py": "X = 1\n"})
        self.assertEqual(ld.lists_of(project).state, ld.NONE)
        self.assertIsNone(lr.apply(project, self.tmp / "backups", NEW))
        configure(locale="en")
        said = setupchecks.language_lists(Path(project.root), project.config)
        self.assertEqual(said["state"], ld.NONE)
        self.assertTrue(said["text"])


class Ambiguous(Base):
    """A project whose files do not show which list is THE list: the tool refuses and names the file."""

    # Two different Python files each hold a table of the project's languages.
    TWO_PY = {
        "tools/a.py": 'LANGS = {\n' + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[:6]) + '}\n',
        "tools/b.py": 'LOCALES = {\n' + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[:6]) + '}\n',
    }

    def test_two_python_tables_refuse_with_the_file_to_edit(self):
        """No guess between two tables: every new language is refused whole, naming the second file; nothing is written."""
        project = make(self.tmp, self.TWO_PY)
        before = {n: self.read(project, n) for n in self.TWO_PY}
        found = ld.lists_of(project)
        self.assertEqual((found.state, found.file), (ld.UNCLEAR, "tools/b.py"))
        result = lr.apply(project, self.tmp / "backups", NEW)
        self.assertEqual([(r.locale, r.file, r.code) for r in result.refused],
                         [("bg", "tools/b.py", lr.AMBIGUOUS), ("fi", "tools/b.py", lr.AMBIGUOUS)])
        self.assertEqual(result.files, ())
        self.assertEqual(before, {n: self.read(project, n) for n in self.TWO_PY})

    def test_competing_files_are_offered_as_a_choice_with_a_default(self):
        """Two Python files competing give one python choice listing both, with the likeliest file preselected."""
        project = make(self.tmp, self.TWO_PY)
        found = ld.lists_of(project)
        self.assertEqual(len(found.choices), 1)
        choice = found.choices[0]
        self.assertEqual((choice.kind, choice.files), ("python", ("tools/a.py", "tools/b.py")))
        # LOCALES says it is the language list; LANGS does not: b.py is the default.
        self.assertEqual(choice.best, "tools/b.py")
        # The project check sends the same choice to the screen.
        said = setupchecks.language_lists(Path(project.root), project.config)
        self.assertEqual(said["choices"], [{"kind": "python", "files": ["tools/a.py", "tools/b.py"], "best": "tools/b.py"}])

    def test_a_pair_beats_a_plain_table_as_the_default(self):
        """A PRIMARY/SECONDARY pair is the shape the tool writes into, so its file is preselected over a bigger table."""
        files = {
            "tools/map.py": 'LANGUAGE_MAP = {\n' + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[:8]) + '}\n',
            "setup/config.py": 'PRIMARY_LANGUAGES = {\n' + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[:4]) + '}\n'
                               'SECONDARY_LANGUAGES = {\n' + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[4:8]) + '}\n',
        }
        found = ld.lists_of(make(self.tmp, files))
        self.assertEqual(found.choices[0].best, "setup/config.py")

    def test_picking_one_file_settles_the_competition(self):
        """Detection run with a pick keeps only that file's list and is then found; no pick leaves it unclear."""
        project = make(self.tmp, self.TWO_PY)
        picked = ld.resolve(project.root, project.config.locales, ["tools/a.py"])
        self.assertEqual(picked.state, ld.FOUND)
        self.assertEqual([e.file for e in picked.entries], ["tools/a.py"])
        # A pick that names no competing file changes nothing: still unclear.
        stale = ld.resolve(project.root, project.config.locales, ["tools/gone.py"])
        self.assertEqual(stale.state, ld.UNCLEAR)

    def test_a_hand_edit_ends_the_refusal_for_that_language(self):
        """A language every found list already names needs no write, so it is not refused."""
        project = make(self.tmp, self.TWO_PY)
        for name in self.TWO_PY:
            path = Path(project.root) / name
            path.write_text(path.read_text(encoding="utf-8").replace("}\n", '    "bg": "Bulgarian",\n}\n'), encoding="utf-8")
        result = lr.apply(project, self.tmp / "backups", ["bg", "fi"])
        self.assertEqual([r.locale for r in result.refused], ["fi"])

    def test_a_table_built_from_others_next_to_literal_entries_is_not_guessed(self):
        """``{**A, "x": ...}`` is not wholly literal: refused with its file."""
        text = 'A = {"de": "German"}\nB = {\n    **A,\n' + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[:5]) + '}\n'
        project = make(self.tmp, {"cfg.py": text})
        found = ld.lists_of(project)
        self.assertEqual((found.state, found.file), (ld.UNCLEAR, "cfg.py"))

    def test_a_non_name_metadata_dict_is_ignored_beside_a_real_table(self):
        """A validator map like ``_LOCALE_SCRIPTS = {'ar': {'arabic'}}`` does not block or compete with a name table."""
        meta = "_LOCALE_SCRIPTS = {\n" + "".join(f'    "{c}": set(),\n' for c in SHIPPED[:6]) + "}\n"
        real = "LANGUAGES = {\n" + "".join(f'    "{c}": "{c}",\n' for c in SHIPPED[:6]) + "}\n"
        project = make(self.tmp, {"checks/validate.py": meta, "config.py": real})
        found = ld.lists_of(project)
        self.assertEqual(found.state, ld.FOUND)
        self.assertEqual([(e.file, e.name) for e in found.entries], [("config.py", "LANGUAGES")])

    def test_a_non_name_metadata_dict_is_excluded_from_competing_choices(self):
        """When two real tables compete, the metadata file is neither the reported error nor a picker choice."""
        meta = "_LOCALE_SCRIPTS = {\n" + "".join(f'    "{c}": set(),\n' for c in SHIPPED[:6]) + "}\n"
        files = {**self.TWO_PY, "checks/validate.py": meta}
        project = make(self.tmp, files)
        found = ld.lists_of(project)
        self.assertEqual((found.state, found.file), (ld.UNCLEAR, "tools/b.py"))
        self.assertEqual(found.choices[0].files, ("tools/a.py", "tools/b.py"))

    def test_a_lone_non_name_metadata_dict_still_refuses(self):
        """When no valid name table exists, a non-name dict still refuses with its file."""
        meta = "_LOCALE_SCRIPTS = {\n" + "".join(f'    "{c}": set(),\n' for c in SHIPPED[:6]) + "}\n"
        project = make(self.tmp, {"checks/validate.py": meta})
        found = ld.lists_of(project)
        self.assertEqual((found.state, found.file), (ld.UNCLEAR, "checks/validate.py"))
        self.assertIn("holds more than names", found.detail)

    def test_a_filter_the_tool_cannot_read_refuses(self):
        """``localeFilters`` written as ``listOf(...)`` is named, not guessed."""
        gradle = 'android {\n  androidResources {\n    localeFilters.addAll(listOf("de", "en", "fr"))\n  }\n}\n'
        project = make(self.tmp, {"app/build.gradle.kts": gradle})
        found = ld.lists_of(project)
        self.assertEqual((found.state, found.file), (ld.UNCLEAR, "app/build.gradle.kts"))
        result = lr.apply(project, self.tmp / "backups", ["bg"])
        self.assertEqual(result.refused[0].code, lr.AMBIGUOUS)

    def test_the_project_check_gives_the_file_and_its_fix(self):
        """The unclear case is a settings note that names the file, with a fix sentence in the same card."""
        configure(locale="en")
        project = make(self.tmp, self.TWO_PY)
        notes = [n for n in setupchecks.notes(Path(project.root), project.config, [])
                 if n["rule_id"] == setupchecks.RULE_LISTS_UNCLEAR]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["evidence"], "tools/b.py")
        self.assertIn("automatically", notes[0]["detail"])
        from hub.configcheck import notefix  # noqa: PLC0415
        self.assertNotEqual(notefix.fix_for(setupchecks.RULE_LISTS_UNCLEAR), t("health.fix._generic"))


class ExplicitOverride(Base):
    """An explicit ``locale_lists`` block still wins, and is not required."""

    def test_the_explicit_block_beats_detection(self):
        """Detection would be ambiguous here; the project's own block names the one table, so bg is written there."""
        files = dict(Ambiguous.TWO_PY)
        project = make(self.tmp, files, extra={"locale_lists": [{"file": "tools/a.py", "format": "py_dict", "name": "LANGS"}]})
        found = ld.lists_of(project)
        self.assertEqual((found.state, found.source), (ld.FOUND, ld.FROM_CONFIG))
        result = lr.apply(project, self.tmp / "backups", ["bg"])
        self.assertEqual([f.file for f in result.files], ["tools/a.py"])
        self.assertNotIn('"bg"', self.read(project, "tools/b.py"))


if __name__ == "__main__":
    unittest.main()
