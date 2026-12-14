"""Regression tests for the Python code-review fixes (passthrough, repeat fix, spacing, encodings, CSV, loops, echo config).

Why: each test pins one finding so it cannot return: ordinary all-caps and number words reach the model, a
"Joiner" key with a real phrase is sent, the repeat fix judges unspaced languages by letters, spacing beside
punctuation is not demanded, console output is decoded with the right code page, the CSV cannot inject formulas,
hub.validate imports without the mark-table scan, and a project can set its own echo key patterns. Fakes only.
"""
from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import locale_tags  # noqa: E402
from hub.engines import program_move  # noqa: E402
from hub.health import sample_csv  # noqa: E402
from hub.project_config import schema as pc  # noqa: E402
from hub.repair import fixes  # noqa: E402
from hub.setup import live  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.validate import ValidateContext, parity  # noqa: E402
from hub.validate import passthrough as pt  # noqa: E402


class PassthroughTests(unittest.TestCase):
    """Findings 1 and 2: only real acronyms, codes and units pass; ordinary words are translated."""

    def test_ordinary_caps_and_number_words_are_translated(self):
        """MENU, EXIT, SALE, LOGIN, "5 min" and "3 ads" are words: never invariant."""
        for text in ("MENU", "EXIT", "SALE", "LOGIN", "5 min", "3 ads", "2 hrs", "10 days"):
            with self.subTest(text=text):
                self.assertFalse(pt.is_invariant_term(text))

    def test_codes_and_measurements_still_pass(self):
        """Acronyms, codes with a digit or hyphen, and listed units stay untranslated."""
        for text in ("UAE", "HVAC", "A2", "ISO-8601", "111 m", "5 km", "20%", "37 °C", "60 km/h", "16 GB", "5kg"):
            with self.subTest(text=text):
                self.assertTrue(pt.is_invariant_term(text))

    def test_joiner_key_needs_a_fragment_value(self):
        """A real phrase under a "Joiner" key is sent; a bare joiner is still skipped by the run."""
        self.assertFalse(pt.is_grammar_fragment("carpentryJoinerTitle", "Joiner Services"))
        for english in ("at", " at ", ", ", " - ", " "):
            with self.subTest(english=english):
                self.assertTrue(pt.is_grammar_fragment("narrativeJoiner", english))
        cfg = pc.parse({"schema": pc.SCHEMA, "locales": ["fr"], "resources": [
            {"name": "app", "adapter": "arb", "source": "en.arb", "pattern": "{file_tag}.arb"}]}, "x")
        row = SimpleNamespace(level="missing", locale="fr", resource_name="app", key="carpentryJoinerTitle",
                              english="Joiner Services")
        self.assertIsNone(runner._skip_reason(row, {"missing"}, set(), cfg))


class RepeatLengthTests(unittest.TestCase):
    """Finding 3: the repeat fix measures unspaced languages by letters, not str.split() words."""

    def test_japanese_collapse_is_accepted(self):
        """"保存 保存 保存" for a three-word English collapses to the one phrase instead of repeat_incomplete."""
        ctx = ValidateContext("ja", "generic")
        english = "Save the file"
        # str.split() sees 1 word against 3 and refused this good result.
        self.assertTrue(fixes._whole_without_repeat(english, "ファイルを保存", ctx))
        self.assertFalse(fixes._whole_without_repeat(english, "保", ctx))

    def test_spaced_language_rule_is_unchanged(self):
        """German still judges by words: one word of a four-word English is refused."""
        ctx = ValidateContext("de", "generic")
        self.assertFalse(fixes._whole_without_repeat("Save the file now", "Speichern", ctx))
        self.assertTrue(fixes._whole_without_repeat("Save the file now", "Datei jetzt speichern", ctx))


class SpacingTests(unittest.TestCase):
    """Finding 12: no space owed beside punctuation or a quote; one shared unspaced list."""

    ENGLISH = "see [[a]]this[[/a]] now"

    def test_punctuation_beside_token_owes_no_space(self):
        """A quote or bracket or stop next to the token is not a glued word."""
        for value in ("siehe «[[a]]das[[/a]]» jetzt", "siehe [[a]]das[[/a]]. jetzt"):
            with self.subTest(value=value):
                self.assertEqual(parity.dropped_flank_spaces(self.ENGLISH, value, "de"), [])

    def test_glued_words_are_still_found_and_touching_tokens_too(self):
        """A letter beside the token still needs the space."""
        self.assertEqual(len(parity.dropped_flank_spaces(self.ENGLISH, "siehe[[a]]das[[/a]]jetzt", "de")), 2)

    def test_extra_unspaced_languages(self):
        """bo, dz and yue join the single list; garble and parity read the same set."""
        for tag in ("bo", "dz", "yue", "zh-HK", "th"):
            self.assertTrue(locale_tags.is_unspaced(tag), tag)
            self.assertEqual(parity.dropped_flank_spaces(self.ENGLISH, "a[[a]]b[[/a]]c", tag), [])
        self.assertFalse(locale_tags.is_unspaced("de"))
        from hub.validate import garble  # noqa: PLC0415
        self.assertIs(garble._NO_SPACE, locale_tags.UNSPACED_LANGUAGES)  # noqa: SLF001


class EncodingTests(unittest.TestCase):
    """Finding 7: console output is decoded as the tool writes it; helpers pass explicit encodings."""

    def test_powershell_sets_utf8_output(self):
        """The script is prefixed so PowerShell writes UTF-8, which the UTF-8 decode then matches."""
        done = SimpleNamespace(returncode=0, stdout="ok", stderr="")
        with mock.patch("subprocess.run", return_value=done) as run:
            program_move._powershell("Get-Date")  # noqa: SLF001
        script = run.call_args.args[0][-1]
        self.assertTrue(script.startswith("[Console]::OutputEncoding"))
        self.assertTrue(script.endswith("Get-Date"))
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")

    def test_tasklist_and_taskkill_use_the_console_code_page(self):
        """tasklist and taskkill are decoded with the OEM page on Windows (not UTF-8)."""
        done = SimpleNamespace(returncode=0, stdout="", stderr="")
        controller = live.WindowsProcessController()
        with mock.patch.object(live.sys, "platform", "win32"), mock.patch("subprocess.run", return_value=done) as run:
            controller.list_processes()
        self.assertEqual(run.call_args.kwargs["encoding"], live._CONSOLE_ENCODING)  # noqa: SLF001
        if sys.platform == "win32":
            self.assertEqual(live._CONSOLE_ENCODING, "oem")  # noqa: SLF001

    def test_nvidia_smi_helpers_pass_explicit_encoding(self):
        """bench.gpu and i18n.vram_report give subprocess an encoding and errors=replace."""
        done = SimpleNamespace(returncode=0, stdout="1, 2\n", stderr="")
        sys.path.insert(0, str(_SHARED / "bench"))
        sys.path.insert(0, str(_SHARED / "i18n"))
        import vram_report  # noqa: PLC0415
        from bench import gpu  # noqa: PLC0415
        with mock.patch.object(gpu, "_nvidia_smi", return_value="nvidia-smi"), \
                mock.patch.object(gpu.subprocess, "run", return_value=done) as run:
            gpu.query_memory()
        self.assertEqual((run.call_args.kwargs["encoding"], run.call_args.kwargs["errors"]), ("utf-8", "replace"))
        with mock.patch.object(vram_report.subprocess, "run", return_value=done) as run:
            vram_report._run(["x"])  # noqa: SLF001
        self.assertEqual((run.call_args.kwargs["encoding"], run.call_args.kwargs["errors"]), ("utf-8", "replace"))


class SampleCsvTests(unittest.TestCase):
    """Finding 9: spreadsheet formulas are neutralized."""

    def test_formula_cells_get_an_apostrophe(self):
        """=, +, -, @ at the start are prefixed; ordinary text and numbers are untouched."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "s.csv"
            sample_csv.write_sample(target, [("de", "k", "=SUM(A1)", "+1", "-x", "@y", "ok", 5)])
            with target.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.reader(handle))
        self.assertEqual(rows[1], ["de", "k", "'=SUM(A1)", "'+1", "'-x", "'@y", "ok", "5"])


class LoopsImportTests(unittest.TestCase):
    """Finding 11: importing hub.validate does not scan the Unicode table."""

    def test_import_builds_no_mark_class(self):
        """Re-executing the module makes no mark-class call; the first loop check makes exactly one."""
        import importlib  # noqa: PLC0415
        from hub.validate import loops  # noqa: PLC0415
        loops = importlib.reload(loops)
        self.assertEqual(loops._mark_class.cache_info().misses, 0)  # noqa: SLF001
        self.assertIsNotNone(loops.run_span("", "Linea Linea Linea"))
        self.assertEqual(loops._mark_class.cache_info().misses, 1)  # noqa: SLF001


class EchoConfigTests(unittest.TestCase):
    """Finding 10: a project sets its own echo key patterns; the default lives in one place."""

    def make(self, **extra) -> pc.ProjectConfig:
        """A minimal parsed config with *extra* top-level keys."""
        return pc.parse({"schema": pc.SCHEMA, "locales": ["fr"], "resources": [
            {"name": "app", "adapter": "arb", "source": "en.arb", "pattern": "{file_tag}.arb"}], **extra}, "x")

    def test_default_and_project_patterns(self):
        """Without the key the hub default applies; with it only the project's patterns do."""
        self.assertTrue(self.make().identical_ok("app", "capitalCityFR", "fr"))
        own = self.make(echo_key_patterns=[r"museumName\d+"])
        self.assertTrue(own.identical_ok("app", "museumName2", "fr"))
        self.assertFalse(own.identical_ok("app", "capitalCityFR", "fr"))

    def test_bad_pattern_is_refused(self):
        """A pattern that does not compile is a settings problem, not a late crash."""
        with self.assertRaises(pc.ConfigError):
            self.make(echo_key_patterns=["("])


if __name__ == "__main__":
    unittest.main()
