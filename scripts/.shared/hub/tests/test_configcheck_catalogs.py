"""Catalog, platform and pipeline-code rules written for QA queue reports (rules_catalogs, rules_code).

Why these tests: each rule closes a filed report when it runs and finds
nothing, so each must (a) fire on the reported pattern, (b) stay silent on
the fixed form, and (c) never pass on a file it could not read.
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

from hub.audit import qa_queue  # noqa: E402
from hub.configcheck import all_rules, checked_rules, rules_catalogs, rules_code, run  # noqa: E402

L10N_YAML = "arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n"
EXTENSION = {"name": "ext", "engines": {"vscode": "^1.90.0"}}


class _Project(unittest.TestCase):
    """A temp project root with a write helper."""

    def setUp(self):
        """A temp project root."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        """Write *text* at *rel* under the root, creating folders."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def found(self, rule) -> list:
        """Findings of one rule over the root."""
        return run(self.root, "p", rules=[rule])


class ArbTests(_Project):
    """Template metadata, descriptions, empty values and the untranslated file."""

    def arb(self, data: dict, yaml: str = L10N_YAML) -> None:
        """An app with l10n.yaml and a template ARB."""
        self.write("app/l10n.yaml", yaml)
        self.write("app/lib/l10n/app_en.arb", json.dumps(data, indent=2))

    def test_no_metadata_and_no_description(self):
        """Keys without @key, and keys without a description, are counted; described keys pass."""
        self.arb({"@@locale": "en", "a": "A", "@a": {"description": "shown on X"},
                  "b": "B", "@b": {"placeholders": {}}, "c": "C"})
        meta = self.found(rules_catalogs.NO_METADATA)
        self.assertEqual(len(meta), 1)
        self.assertIn("1 of 3 key(s) have no @metadata", meta[0].detail)
        self.assertTrue(meta[0].evidence.startswith("app/lib/l10n/app_en.arb:"))
        desc = self.found(rules_catalogs.NO_DESCRIPTION)
        self.assertIn("2 of 3 key(s) have no description", desc[0].detail)
        self.assertIn("b, c", desc[0].detail)

    def test_fixed_template_is_clean(self):
        """Every key described: no finding from the three template rules."""
        self.arb({"a": "A", "@a": {"description": "x"}, "e": "", "@e": {"description": "empty on purpose"}})
        for rule in (rules_catalogs.NO_METADATA, rules_catalogs.NO_DESCRIPTION, rules_catalogs.EMPTY_VALUE):
            self.assertEqual(self.found(rule), [], rule.rule_id)

    def test_empty_value_needs_a_description(self):
        """An empty value is flagged unless its description says it is empty on purpose."""
        self.arb({"a": "A", "empty": "", "@empty": {},
                  "plain": "", "@plain": {"description": "Subtitle shown when the list has no items"},
                  "marked": "", "@marked": {"description": "Intentionally blank: the widget hides it"}})
        found = self.found(rules_catalogs.EMPTY_VALUE)
        self.assertEqual([f.detail.split()[1] for f in found], ["empty", "plain"])
        line = int(found[0].evidence.rsplit(":", 1)[1])
        lines = (self.root / "app/lib/l10n/app_en.arb").read_text(encoding="utf-8").splitlines()
        self.assertIn('"empty"', lines[line - 1])

    def test_damaged_template_is_a_finding(self):
        """A template the rule cannot parse never passes."""
        self.write("app/l10n.yaml", L10N_YAML)
        self.write("app/lib/l10n/app_en.arb", "{not json")
        for rule in (rules_catalogs.NO_METADATA, rules_catalogs.NO_DESCRIPTION, rules_catalogs.EMPTY_VALUE):
            self.assertIn("not valid JSON", self.found(rule)[0].detail)

    def test_placeholder_unused(self):
        """A declared name the English dropped is listed; names used plainly or as a plural argument pass.

        Ported from contacts sync_arb_placeholders.py: gen-l10n makes every declared name an argument.
        """
        self.arb({"a": "Hi {name}", "@a": {"placeholders": {"name": {}, "count": {}}},
                  "b": "{count, plural, one{# file} other{# files}}", "@b": {"placeholders": {"count": {}}},
                  "c": "Plain", "@c": {"description": "no placeholders block"}})
        found = self.found(rules_catalogs.PLACEHOLDER_UNUSED)
        self.assertEqual(len(found), 1)
        self.assertIn("1 declared placeholder(s)", found[0].detail)
        self.assertIn("a.count", found[0].detail)
        # The evidence line is the key's @ entry, where the stale name is written.
        line = int(found[0].evidence.rsplit(":", 1)[1])
        lines = (self.root / "app/lib/l10n/app_en.arb").read_text(encoding="utf-8").splitlines()
        self.assertIn('"@a"', lines[line - 1])

    def test_placeholder_unused_clean_and_damaged(self):
        """Every declared name used: clean; an unreadable template is a finding, never a pass."""
        self.arb({"a": "Hi {name}", "@a": {"placeholders": {"name": {}}}})
        self.assertEqual(self.found(rules_catalogs.PLACEHOLDER_UNUSED), [])
        self.write("app/lib/l10n/app_en.arb", "{not json")
        self.assertIn("not valid JSON", self.found(rules_catalogs.PLACEHOLDER_UNUSED)[0].detail)

    def test_untranslated_messages_file(self):
        """Unset: finding; set, or a comment recording the decision: clean."""
        self.arb({"a": "A"})
        self.assertEqual(len(self.found(rules_catalogs.UNTRANSLATED_UNSET)), 1)
        self.arb({"a": "A"}, L10N_YAML + "untranslated-messages-file: untranslated.json\n")
        self.assertEqual(self.found(rules_catalogs.UNTRANSLATED_UNSET), [])
        self.arb({"a": "A"}, L10N_YAML + "# untranslated-messages-file is left out: too slow\n")
        self.assertEqual(self.found(rules_catalogs.UNTRANSLATED_UNSET), [])

    def test_no_l10n_yaml_does_not_apply(self):
        """Without l10n.yaml the ARB rules do not run, so they cannot vouch for anything."""
        self.write("lib/l10n/app_en.arb", "{}")
        self.assertEqual(checked_rules(self.root, rules_catalogs.RULES[:6]), [])


class PlatformTests(_Project):
    """iOS CFBundleLocalizations and Android localeConfig for multi-locale apps."""

    def app(self, locales: int = 2) -> None:
        """A Flutter app with *locales* ARB files and both platform folders."""
        self.write("l10n.yaml", L10N_YAML)
        for code in ("en", "de", "fr")[:locales]:
            self.write(f"lib/l10n/app_{code}.arb", "{}")
        self.write("ios/Runner/Info.plist", "<plist><dict><key>CFBundleName</key></dict></plist>")
        self.write("android/app/src/main/AndroidManifest.xml", "<manifest>\n  <application android:label=\"x\">\n")
        self.write("android/app/build.gradle", "android {}\n")

    def test_missing_declarations_found(self):
        """Two locales, no CFBundleLocalizations, no localeConfig: one finding each."""
        self.app()
        self.assertEqual([f.evidence for f in self.found(rules_catalogs.IOS_LOCALES)], ["ios/Runner/Info.plist"])
        self.assertEqual([f.evidence for f in self.found(rules_catalogs.ANDROID_LOCALES)],
                         ["android/app/src/main/AndroidManifest.xml:2"])

    def test_declared_or_english_only_is_clean(self):
        """Declared locales, a generated localeConfig, or one locale only: no finding."""
        self.app(locales=1)
        self.assertEqual(self.found(rules_catalogs.IOS_LOCALES), [])
        self.app()
        self.write("ios/Runner/Info.plist", "<plist><key>CFBundleLocalizations</key></plist>")
        self.write("android/app/build.gradle", "android { androidResources { generateLocaleConfig true } }\n")
        self.assertEqual(self.found(rules_catalogs.IOS_LOCALES), [])
        self.assertEqual(self.found(rules_catalogs.ANDROID_LOCALES), [])


class ResxTests(_Project):
    """Empty values in default global resources."""

    def test_empty_default_values_counted(self):
        """Default file counted; culture files and other folders are not."""
        body = '<root>\n<data name="a"><value>A</value></data>\n<data name="b">\n<value />\n</data>\n' \
               '<data name="c"><value></value></data>\n</root>\n'
        self.write("Site/App_GlobalResources/Pages.resx", body)
        self.write("Site/App_GlobalResources/Pages.en-AU.resx", body)
        self.write("Site/Other/Pages.resx", body)
        found = self.found(rules_catalogs.RESX_EMPTY)
        self.assertEqual([f.evidence for f in found], ["Site/App_GlobalResources/Pages.resx:4"])
        self.assertIn("2 empty default value(s)", found[0].detail)


class CodeTests(_Project):
    """Load errors read as empty, literal notifications, the l10n field and temp files."""

    def test_json_error_returning_empty(self):
        """except ...JSONDecodeError: return {} is flagged; a missing-file-only handler is not."""
        self.write("scripts/load.py", "import json\n\ndef load(p):\n    try:\n        return json.loads(p.read_text())\n"
                   "    except (json.JSONDecodeError, OSError):\n        return {}\n")
        self.write("scripts/fixed.py", "def load(p):\n    try:\n        return read(p)\n"
                   "    except FileNotFoundError:\n        return {}\n")
        self.write("scripts/raises.py", "def load(p):\n    try:\n        return read(p)\n"
                   "    except json.JSONDecodeError as exc:\n        raise LoadError(p) from exc\n")
        self.assertEqual([f.evidence for f in self.found(rules_code.LOAD_SWALLOWS)], ["scripts/load.py:6"])

    def test_literal_notifications(self):
        """Literal messages are flagged once (compiled copies skipped); l10n.t messages are not."""
        self.write("package.json", json.dumps(EXTENSION))
        src = "vscode.window.showWarningMessage('Export failed');\nwindow.showInformationMessage(l10n.t('ok'));\n"
        self.write("src/a.ts", src)
        self.write("src/a.js", src)
        self.write("out-test/a.js", src)
        self.assertEqual([f.evidence for f in self.found(rules_code.LITERAL_NOTIFY)], ["src/a.ts:1"])

    def test_l10n_field(self):
        """l10n.t( without the manifest field is flagged with the call count; with the field it passes."""
        self.write("package.json", json.dumps(EXTENSION))
        self.write("src/a.ts", "l10n.t('a'); vscode.l10n.t('b');\n")
        found = self.found(rules_code.L10N_FIELD)
        self.assertIn("2 l10n.t( call(s)", found[0].detail)
        self.write("package.json", json.dumps({**EXTENSION, "l10n": "./l10n"}))
        self.assertEqual(self.found(rules_code.L10N_FIELD), [])

    def test_tmp_files_ignored(self):
        """Bundle temp files must be excluded by both ignore files."""
        self.write("package.json", json.dumps(EXTENSION))
        self.write("l10n/bundle.l10n.json", "{}")
        self.write("scripts/save.py", "tmp = path.with_suffix('.tmp')\n")
        found = self.found(rules_code.TMP_IGNORED)
        self.assertIn(".gitignore or .vscodeignore", found[0].detail)
        self.write(".gitignore", "l10n/*.tmp\n")
        self.write(".vscodeignore", "**/*.tmp\n")
        self.assertEqual(self.found(rules_code.TMP_IGNORED), [])

    def test_tmp_middle_double_star(self):
        """saropa-log-capture's "l10n/**/*.tmp" in both files covers l10n/*.tmp; a pattern for another folder does not."""
        self.write("package.json", json.dumps(EXTENSION))
        self.write("l10n/bundle.l10n.json", "{}")
        self.write("scripts/save.py", "tmp = path.with_suffix('.tmp')\n")
        self.write(".gitignore", "l10n/**/*.tmp\n")
        self.write(".vscodeignore", "l10n/**/*.tmp\n")
        self.assertEqual(self.found(rules_code.TMP_IGNORED), [])
        # The real gap still fires: the .vscodeignore pattern names a different folder.
        self.write(".vscodeignore", "media/**/*.tmp\n")
        self.assertIn(".vscodeignore", self.found(rules_code.TMP_IGNORED)[0].detail)

    def test_literal_notification_on_next_line(self):
        """saropa-log-capture: the literal on the line after the call is flagged (was missed); l10n.t is not."""
        self.write("package.json", json.dumps(EXTENSION))
        self.write("src/b.ts", "vscode.window.showErrorMessage(\n  'Export failed',\n);\n"
                   "vscode.window.showWarningMessage(\n  l10n.t('ok'),\n);\n"
                   "// vscode.window.showWarningMessage('commented out');\n")
        self.assertEqual([f.evidence for f in self.found(rules_code.LITERAL_NOTIFY)], ["src/b.ts:1"])


class RegistryTests(unittest.TestCase):
    """The new rules are registered and link the reports they were written for."""

    def test_registered(self):
        """doctor and audit run them."""
        ids = {r.rule_id for r in all_rules()}
        for rule in rules_catalogs.RULES + rules_code.RULES:
            self.assertIn(rule.rule_id, ids)

    def test_section_zero_refs_indexed(self):
        """"saropa_lints S0-L1" carries an identifier the QA intake can match."""
        index = qa_queue.rule_index()
        self.assertIn("code.load_error_returns_empty", index[("saropa_lints", "S0-L1")])
        self.assertIn("arb.template_key_no_metadata", index[("saropa_kykto", "K4")])


if __name__ == "__main__":
    unittest.main()
