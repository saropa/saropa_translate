"""Settings rules for the error types no check found (plan detect_missed_error_types, Part 1).

Why these tests: the 2026-11-30 error report listed error types the hub did not
detect. Each rule gets at least one small synthetic project that triggers it
and one that is silent, as the plan's acceptance lines ask:

* E03 ``ci.l10n_tests_unwired``: a locale test with no test command anywhere;
  the same with ``npm test`` in a workflow; pytest ``testpaths``, a mocha
  spec and a Dart skipped tag that leave the test out.
* C04 ``locales.legacy_code`` (each legacy tag) and
  ``locales.platform_codes_disagree`` (matching and mismatching folders).
* D11 ``engine.prompt_cut_short`` and ``engine.prompt_code_only``.
* D07 ``code.failure_exit_zero`` (Python and JS shapes).
* A17 ``code.sentence_from_pieces`` and ``plural.count_without_plural``.
* D06 ``code.dry_run_writes``.

No real project is read: every tree is written to a temporary folder here.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.configcheck import (rules_catalogs, rules_code, rules_code_flow, rules_engine, rules_hooks,  # noqa: E402
                             rules_locale_codes, run)
from hub.configcheck.runner import all_rules  # noqa: E402
from hub.configcheck import notefix  # noqa: E402
from hub.l10n import configure, t  # noqa: E402


class _Tree(unittest.TestCase):
    """A temporary project folder per test, filled with the files a test names."""

    def setUp(self):
        """An empty project folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="missed_types_")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "project"
        self.root.mkdir()

    def write(self, files: dict[str, str]) -> Path:
        """Write each relative path with its text; returns the project folder."""
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return self.root

    def found(self, rule) -> list[str]:
        """``evidence`` of each finding of *rule* on the project."""
        return [f.evidence for f in run(self.root, "fixture", rules=[rule])]

    def details(self, rule) -> list[str]:
        """``detail`` of each finding of *rule* on the project."""
        return [f.detail for f in run(self.root, "fixture", rules=[rule])]


class RegistryTests(unittest.TestCase):
    """Every new rule is registered and has its own title and fix sentence."""

    IDS = ("ci.l10n_tests_unwired", "locales.legacy_code", "locales.platform_codes_disagree",
           "engine.prompt_cut_short", "engine.prompt_code_only", "code.failure_exit_zero",
           "code.sentence_from_pieces", "plural.count_without_plural", "code.dry_run_writes")

    def test_registered_with_texts(self):
        """Listed in the settings rule list; a title and a fix that are not the generic fallbacks."""
        configure(locale="en")
        registered = {rule.rule_id for rule in all_rules()}
        for rule_id in self.IDS:
            self.assertIn(rule_id, registered)
            self.assertNotEqual(notefix.fix_for(rule_id), t("health.fix._generic"), rule_id)
            self.assertNotEqual(t(f"health.title.{rule_id}"), f"health.title.{rule_id}", rule_id)


class TestsUnwiredTests(_Tree):
    """E03: localization tests that never run."""

    TEST = {"test/l10n/test_keys.py": "def test_keys():\n    assert True\n"}

    def test_no_test_command_flags(self):
        """A locale test and nothing that runs tests: one finding at the test file."""
        self.write(self.TEST)
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), ["test/l10n/test_keys.py"])

    def test_npm_test_in_workflow_is_silent(self):
        """The same project with npm test in a workflow: the test runs."""
        self.write({**self.TEST, ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - run: npm test\n"})
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), [])

    def test_testpaths_leaving_it_out_flags(self):
        """pytest runs in CI, but testpaths names another folder."""
        self.write({**self.TEST, ".github/workflows/ci.yml": "steps:\n  - run: pytest\n",
                    "pytest.ini": "[pytest]\ntestpaths = unit\n"})
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), ["test/l10n/test_keys.py"])
        self.assertIn("testpaths", self.details(rules_hooks.TESTS_UNWIRED)[0])

    def test_testpaths_including_it_is_silent(self):
        """testpaths that holds the test's folder: collected."""
        self.write({**self.TEST, ".github/workflows/ci.yml": "steps:\n  - run: pytest\n",
                    "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = [\"test\"]\n"})
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), [])

    def test_ignore_option_flags(self):
        """addopts --ignore of the test's folder leaves it out."""
        self.write({**self.TEST, ".github/workflows/ci.yml": "steps:\n  - run: pytest\n",
                    "setup.cfg": "[tool:pytest]\naddopts = -q --ignore=test/l10n\n"})
        self.assertIn("--ignore", self.details(rules_hooks.TESTS_UNWIRED)[0])

    def test_test_script_alone_is_not_a_caller(self):
        """package.json "test": "mocha" defines the command; nothing runs it."""
        self.write({"src/test/i18n.test.ts": "x", "package.json": '{"scripts": {"test": "mocha"}}'})
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), ["src/test/i18n.test.ts"])

    def test_mocha_spec_missing_the_name_flags(self):
        """npm test runs from vscode:prepublish, but the mocha spec names *.spec.js files only."""
        self.write({"src/test/i18n.test.ts": "x", ".mocharc.json": '{"spec": "out/**/*.spec.js"}',
                    "package.json": '{"scripts": {"test": "mocha", "vscode:prepublish": "npm test"}}'})
        self.assertIn("spec", self.details(rules_hooks.TESTS_UNWIRED)[0])

    def test_mocha_spec_matching_the_compiled_name_is_silent(self):
        """A spec on the compiled .js copy covers the .ts source of the same name."""
        self.write({"src/test/i18n.test.ts": "x", ".mocharc.json": '{"spec": "out/test/**/*.test.js"}',
                    "package.json": '{"scripts": {"test": "mocha", "vscode:prepublish": "npm test"}}'})
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), [])

    def test_dart_skipped_tag_flags(self):
        """flutter test runs, but dart_test.yaml skips the tag the locale test carries."""
        self.write({"test/l10n_test.dart": "@Tags(['l10n'])\nvoid main() {}\n",
                    "dart_test.yaml": "tags:\n  l10n:\n    skip: slow\n",
                    ".github/workflows/ci.yml": "steps:\n  - run: flutter test\n"})
        self.assertIn("skips its tag 'l10n'", self.details(rules_hooks.TESTS_UNWIRED)[0])

    def test_other_tests_are_not_judged(self):
        """A test file that is not about localization is not this rule's subject."""
        self.write({"test/test_math.py": "def test_x():\n    pass\n"})
        self.assertEqual(self.found(rules_hooks.TESTS_UNWIRED), [])


class LegacyCodeTests(_Tree):
    """C04: withdrawn or ambiguous tags in catalog names and locale lists."""

    def test_each_legacy_tag_in_a_list(self):
        """iw, in, ji, no, zh-CHS and zh-CHT each give a finding with the modern tag."""
        self.write({"tool.py": 'SUPPORTED_LOCALES = ["de", "iw", "in", "ji", "no", "zh-CHS", "zh-CHT"]\n'})
        details = " ".join(self.details(rules_locale_codes.LEGACY_CODE))
        for old, new in (("iw", "he"), ("in", "id"), ("ji", "yi"), ("no", "nb"), ("zh-CHS", "zh-Hans"),
                         ("zh-CHT", "zh-Hant")):
            self.assertIn(f"'{old}'; use {new}", details)

    def test_catalog_file_name(self):
        """app_iw.arb beside app_en.arb is reported at the file."""
        self.write({"lib/l10n/app_en.arb": "{}", "lib/l10n/app_de.arb": "{}", "lib/l10n/app_iw.arb": "{}"})
        self.assertEqual(self.found(rules_locale_codes.LEGACY_CODE), ["lib/l10n/app_iw.arb"])

    def test_modern_tags_are_silent(self):
        """he, id, nb and zh-Hans: nothing to say."""
        self.write({"tool.py": 'SUPPORTED_LOCALES = ["he", "id", "nb", "zh-Hans"]\n',
                    "lib/l10n/app_en.arb": "{}", "lib/l10n/app_he.arb": "{}"})
        self.assertEqual(self.found(rules_locale_codes.LEGACY_CODE), [])


class PlatformCodesTests(_Tree):
    """C04: iOS and Android locale folders against the catalog tags."""

    CATALOGS = {"lib/l10n/app_en.arb": "{}", "lib/l10n/app_de.arb": "{}", "lib/l10n/app_zh_CN.arb": "{}"}

    def test_matching_sets_are_silent(self):
        """de and zh-Hans (iOS), de and b+zh+Hans (Android) match de and zh_CN after normalizing."""
        self.write({**self.CATALOGS, "ios/Runner/de.lproj/InfoPlist.strings": "",
                    "ios/Runner/zh-Hans.lproj/InfoPlist.strings": "", "ios/Runner/en.lproj/InfoPlist.strings": "",
                    "ios/Runner/Base.lproj/Main.strings": "",
                    "android/app/src/main/res/values-de/strings.xml": "<resources/>",
                    "android/app/src/main/res/values-b+zh+Hans/strings.xml": "<resources/>",
                    "android/app/src/main/res/values-night/strings.xml": "<resources/>"})
        self.assertEqual(self.found(rules_locale_codes.PLATFORM_CODES), [])

    def test_mismatches_are_one_note_each(self):
        """An iOS ja folder with no catalog, and the zh catalog with no iOS folder."""
        self.write({**self.CATALOGS, "ios/Runner/de.lproj/InfoPlist.strings": "",
                    "ios/Runner/ja.lproj/InfoPlist.strings": ""})
        self.assertEqual(sorted(self.details(rules_locale_codes.PLATFORM_CODES)),
                         ["catalog language 'zh-hans' has no iOS locale folder, so the app does not offer it there",
                          "iOS has a 'ja' locale folder, but no catalog has that language"])

    def test_no_platform_folders_is_silent(self):
        """A project with catalogs and no platform folders has nothing to compare."""
        self.write(self.CATALOGS)
        self.assertEqual(self.found(rules_locale_codes.PLATFORM_CODES), [])


class PromptTests(_Tree):
    """D11: prompts with a cut-off text and prompts that give only the code."""

    def test_sliced_text_and_code_only_flag(self):
        """A context sliced before the prompt and a text sliced in it; the locale given only as a code."""
        self.write({"scripts/engine.py": (
            "def build(text, locale, context):\n"
            "    context = context[:500]\n"
            "    return f\"\"\"Translate the text into {locale}.\n"
            "Context: {context}\n"
            "Text: {text[:200]}\"\"\"\n")})
        self.assertEqual(self.found(rules_engine.PROMPT_CUT_SHORT), ["scripts/engine.py:2", "scripts/engine.py:5"])
        self.assertEqual(self.found(rules_engine.PROMPT_CODE_ONLY), ["scripts/engine.py:3"])

    def test_name_lookup_and_whole_text_are_silent(self):
        """A prompt with the language name looked up and the whole text."""
        self.write({"scripts/engine.py": (
            "LANGUAGE_NAMES = {'de': 'German'}\n"
            "def build(text, locale):\n"
            "    name = LANGUAGE_NAMES[locale]\n"
            "    return f'Translate the text into {name} ({locale}).\\nText: {text}'\n")})
        self.assertEqual(self.found(rules_engine.PROMPT_CUT_SHORT), [])
        self.assertEqual(self.found(rules_engine.PROMPT_CODE_ONLY), [])

    def test_ts_substring_in_prompt_flags(self):
        """${text.substring(0, 300)} inside a template prompt."""
        self.write({"src/engine.ts": "const p = `Translate into ${languageName} (${locale}): ${text.substring(0, 300)}`;\n"
                                     "const languageName = names[locale];\n"})
        self.assertEqual(self.found(rules_engine.PROMPT_CUT_SHORT), ["src/engine.ts:1"])
        self.assertEqual(self.found(rules_engine.PROMPT_CODE_ONLY), [])


class FailureExitZeroTests(_Tree):
    """D07: failures that end in exit code 0."""

    def test_swallowed_error_in_locale_loop_flags(self):
        """except: print + continue inside a for-locale loop."""
        self.write({"scripts/translate_all.py": (
            "import sys\n"
            "def main():\n"
            "    for locale in ['de', 'fr']:\n"
            "        try:\n"
            "            translate(locale)\n"
            "        except Exception as exc:\n"
            "            print(f'failed {locale}: {exc}')\n"
            "            continue\n"
            "    return 0\n")})
        self.assertEqual(self.found(rules_code_flow.FAILURE_EXIT_ZERO), ["scripts/translate_all.py:6"])

    def test_counted_but_exit_zero_flags(self):
        """A failure counter and an unconditional sys.exit(0)."""
        self.write({"scripts/translate_keys.py": (
            "import sys\n"
            "failures = 0\n"
            "for key in KEYS:\n"
            "    try:\n"
            "        translate(key, 'locale')\n"
            "    except Exception:\n"
            "        failures += 1\n"
            "sys.exit(0)\n")})
        self.assertEqual(self.found(rules_code_flow.FAILURE_EXIT_ZERO), ["scripts/translate_keys.py:8"])

    def test_main_return_zero_through_sys_exit_flags(self):
        """sys.exit(main()) with main always returning 0 after counting failures."""
        self.write({"scripts/translate.py": (
            "import sys\n"
            "def main():\n"
            "    errors = []\n"
            "    for locale in LOCALES:\n"
            "        try:\n"
            "            run(locale)\n"
            "        except OSError as exc:\n"
            "            errors.append(exc)\n"
            "    return 0\n"
            "sys.exit(main())\n")})
        self.assertEqual(self.found(rules_code_flow.FAILURE_EXIT_ZERO), ["scripts/translate.py:9"])

    def test_counted_and_non_zero_exit_is_silent(self):
        """Failures counted and passed to the exit code."""
        self.write({"scripts/translate.py": (
            "import sys\n"
            "failures = 0\n"
            "for locale in LOCALES:\n"
            "    try:\n"
            "        run(locale)\n"
            "    except Exception:\n"
            "        failures += 1\n"
            "sys.exit(1 if failures else 0)\n")})
        self.assertEqual(self.found(rules_code_flow.FAILURE_EXIT_ZERO), [])

    def test_js_catch_only_logs_flags(self):
        """console.error alone in a catch inside for (const locale of ...)."""
        self.write({"scripts/run.js": (
            "// translate every locale\n"
            "for (const locale of locales) {\n"
            "  try {\n"
            "    run(locale);\n"
            "  } catch (e) {\n"
            "    console.error(e);\n"
            "  }\n"
            "}\n")})
        self.assertEqual(self.found(rules_code_flow.FAILURE_EXIT_ZERO), ["scripts/run.js:5"])

    def test_non_translation_script_is_silent(self):
        """A loop over items in a script that is not about translation."""
        self.write({"scripts/backup.py": (
            "for key in KEYS:\n"
            "    try:\n"
            "        copy(key)\n"
            "    except OSError:\n"
            "        pass\n")})
        self.assertEqual(self.found(rules_code_flow.FAILURE_EXIT_ZERO), [])


class SentencePiecesTests(_Tree):
    """A17: sentences built from pieces, and counts with no plural."""

    def test_ts_shapes_flag(self):
        """t('a') + n + t('b'), `${t('a')} ${t('b')}` and t('a') + ' files'."""
        self.write({"src/view.ts": ("const x = t('a') + n + t('b');\n"
                                    "const y = `${t('a')} ${t('b')}`;\n"
                                    "const w = t('a') + ' files';\n"
                                    "const v = t('a') + ': ';\n"
                                    "const u = `${t('a')}: ${count}`;\n")})
        self.assertEqual(self.found(rules_code.SENTENCE_PIECES), ["src/view.ts:1", "src/view.ts:2", "src/view.ts:3"])

    def test_dart_shapes_flag(self):
        """Two interpolated lookups, and a lookup plus a word; a lookup with a value only is silent."""
        self.write({"lib/view.dart": ("final a = '${l10n.hello} ${l10n.world}';\n"
                                      "final b = '${l10n.files}: $count';\n"
                                      "final c = l10n.hello + ' world';\n")})
        self.assertEqual(self.found(rules_code.SENTENCE_PIECES), ["lib/view.dart:1", "lib/view.dart:3"])

    def test_count_without_plural(self):
        """{count} files with no plural is reported; an ICU plural and a name placeholder are not."""
        self.write({"l10n.yaml": "arb-dir: lib/l10n\n",
                    "lib/l10n/app_en.arb": ('{\n  "files": "{count} files",\n'
                                            '  "ok": "{count, plural, =1{1 file} other{{count} files}}",\n'
                                            '  "hello": "Hello {name}"\n}\n')})
        findings = run(self.root, "fixture", rules=[rules_catalogs.COUNT_NO_PLURAL])
        self.assertEqual([(f.evidence, f.detail) for f in findings],
                         [("lib/l10n/app_en.arb:2", "1 English text(s) show a count with no ICU plural: files")])

    def test_plural_only_is_silent(self):
        """Every count already in a plural: nothing to report."""
        self.write({"l10n.yaml": "arb-dir: lib/l10n\n",
                    "lib/l10n/app_en.arb": '{"ok": "{count, plural, =1{1 file} other{{count} files}}"}'})
        self.assertEqual(self.found(rules_catalogs.COUNT_NO_PLURAL), [])


class DryRunWritesTests(_Tree):
    """D06: a dry run that writes."""

    HEAD = ("import argparse, json\nfrom pathlib import Path\n"
            "parser = argparse.ArgumentParser()\nparser.add_argument('--dry-run', action='store_true')\n"
            "args = parser.parse_args()\n")

    def test_unguarded_write_flags(self):
        """A write_text with no dry-run test; the guarded one below it is not reported."""
        self.write({"scripts/sync.py": self.HEAD + ("out = Path('l10n/de.json')\n"
                                                    "out.write_text('{}')\n"
                                                    "if not args.dry_run:\n"
                                                    "    out.write_text('{}')\n")})
        self.assertEqual(self.found(rules_code_flow.DRY_RUN_WRITES), ["scripts/sync.py:7"])

    def test_early_return_is_silent(self):
        """An early exit on the flag guards every write after it, open(..., 'w') included."""
        self.write({"scripts/sync.py": self.HEAD + ("if args.dry_run:\n"
                                                    "    print('would write')\n"
                                                    "    raise SystemExit(0)\n"
                                                    "with open('l10n/de.json', 'w') as handle:\n"
                                                    "    json.dump({}, handle)\n")})
        self.assertEqual(self.found(rules_code_flow.DRY_RUN_WRITES), [])

    def test_guarded_function_is_silent(self):
        """A function that takes the flag and returns before writing."""
        self.write({"scripts/sync.py": ("import os\n"
                                        "def save(path, text, dry_run=False):\n"
                                        "    if dry_run:\n"
                                        "        return\n"
                                        "    os.replace(path + '.tmp', path)\n")})
        self.assertEqual(self.found(rules_code_flow.DRY_RUN_WRITES), [])

    def test_script_without_flag_is_silent(self):
        """A script that offers no dry run makes no promise."""
        self.write({"scripts/sync.py": "from pathlib import Path\nPath('x.json').write_text('{}')\n"})
        self.assertEqual(self.found(rules_code_flow.DRY_RUN_WRITES), [])


if __name__ == "__main__":
    unittest.main()
