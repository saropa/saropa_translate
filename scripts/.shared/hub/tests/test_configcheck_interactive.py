"""Interactive-default rule (WS06 task 5): a menu default that starts machine translation.

Why this test: the audit's only critical finding (drift advisor #1) is a
menu whose default on Enter or EOF is "3" or "5", both of which call
run_translate_action(..., confirmed=True). The fail fixture reproduces that
pattern from the audit text; the pass fixture defaults to audit or exit.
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

from hub.configcheck import rules_interactive, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "interactive"
RULE = rules_interactive.DEFAULT_STARTS_MT


class InteractiveDefaultTests(unittest.TestCase):
    """Triggering and passing menus."""

    def test_default_starts_translation(self):
        """The conditional default "3" is reported once, as critical, citing the translate call."""
        findings = run(FIXTURES / "fail", "saropa_drift_advisor", rules=[RULE])
        self.assertEqual([f.evidence for f in findings], ["scripts/l10n/cli.py:12"])
        self.assertEqual(findings[0].severity, "critical")
        self.assertIn("run_translate_action", findings[0].detail)
        self.assertEqual(findings[0].audit_ref, "saropa_drift_advisor #1")

    def test_safe_defaults_pass(self):
        """Defaults "1"/"0" and a preview default "2" (read-only name) are not reported."""
        self.assertEqual(run(FIXTURES / "pass", "fixture", rules=[RULE]), [])

    def test_option_default_ignored(self):
        """An argparse default equal to a translate choice is not a menu default."""
        choices = rules_interactive._mt_choices(
            (FIXTURES / "fail" / "scripts" / "l10n" / "cli.py").read_text(encoding="utf-8").splitlines())
        self.assertEqual(set(choices), {"3", "4", "5"})
        lines = [f.evidence for f in run(FIXTURES / "fail", "fixture", rules=[RULE])]
        self.assertNotIn("scripts/l10n/cli.py:6", lines)


def project(test, tree):
    """Temporary project holding *tree* ({relative path: text}); removed after the test."""
    tmp = tempfile.TemporaryDirectory(prefix="ws06_interactive_")
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    for rel_path, text in tree.items():
        (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (root / rel_path).write_text(text, encoding="utf-8")
    return root


def evidence(root):
    """Evidence strings of the interactive rule on the temporary project *root*."""
    return [f.evidence for f in run(root, "fixture", rules=[RULE])]


def helper_menu(returns: str) -> str:
    """A drift-style menu: the default comes from a helper; choices past 0-2 fall through to translation.

    *returns* is the helper's body (its return statements).
    """
    return ("def _resolve_menu_default(report):\n"
            f"{returns}"
            "\n\n"
            "def interactive_menu(\n"
            "    emit=print,\n"
            ") -> int:\n"
            "    default, hint = _resolve_menu_default(audit())\n"
            "    choice = ask_choice(\n"
            "        f\"Choice - {hint}\",\n"
            "        (\"1\", \"2\", \"3\", \"4\", \"0\"),\n"
            "        default,\n"
            "    )\n"
            "    if choice == \"0\":\n"
            "        return 0\n"
            "    if choice == \"1\":\n"
            "        return run_audit_action(emit)\n"
            "    if choice == \"2\":\n"
            "        return run_sync_action(emit)\n"
            "    scope = \"gaps\" if choice in (\"3\", \"4\") else \"low\"\n"
            "    return actions.run_translate_action(emit, scope, confirmed=True)\n")


def wrapper_menu(default: str) -> str:
    """A log-capture-style menu: branches call a local wrapper that runs translation unless given None."""
    return ("def _sync_translate_reaudit(locales, scope=\"gaps\"):\n"
            "    run_sync()\n"
            "    if locales is not None:\n"
            "        run_translate(locales, scope=scope)\n"
            "    return 0\n"
            "\n\n"
            "def menu():\n"
            f"    default = \"{default}\"\n"
            "    choice = input().strip() or default\n"
            "    if choice == \"2\":\n"
            "        return _sync_translate_reaudit(None)\n"
            "    if choice == \"3\":\n"
            "        return _sync_translate_reaudit(all_locales(), \"gaps\")\n"
            "    return 1\n")


class FunctionLogicTests(unittest.TestCase):
    """Defaults and translate choices decided by function logic (drift advisor #1, log-capture)."""

    def test_helper_default_with_fallthrough_reported(self):
        """A helper returning "3" and choice 3 reaching the translate call past early returns fires."""
        root = project(self, {"scripts/l10n/cli.py": helper_menu(
            "    if stale(report):\n        return \"2\", \"sync\"\n"
            "    if gaps(report):\n        return \"3\", \"translate gaps\"\n"
            "    return \"1\", \"nothing\"\n")})
        found = run(root, "fixture", rules=[RULE])
        self.assertEqual([f.evidence for f in found], ["scripts/l10n/cli.py:12"])
        self.assertIn("'3'", found[0].detail)

    def test_helper_default_safe_passes(self):
        """The same menu whose helper only returns the early-return choices (sync, audit) passes."""
        root = project(self, {"scripts/l10n/cli.py": helper_menu(
            "    if stale(report):\n        return \"2\", \"sync\"\n    return \"1\", \"nothing\"\n")})
        self.assertEqual(evidence(root), [])

    def test_local_wrapper_reported(self):
        """A default branch calling a local wrapper that runs run_translate fires (its name says audit)."""
        root = project(self, {"scripts/verify/l10n_cli.py": wrapper_menu("3")})
        self.assertEqual(evidence(root), ["scripts/verify/l10n_cli.py:9"])

    def test_wrapper_called_with_none_passes(self):
        """The sync-only choice calls the wrapper with None (translation skipped); as the default it passes."""
        root = project(self, {"scripts/verify/l10n_cli.py": wrapper_menu("2")})
        self.assertEqual(evidence(root), [])


class OptionDefaultTests(unittest.TestCase):
    """Command-line option defaults and read-only names are not menu defaults (contacts, log-capture)."""

    _PARSER = ("import argparse\n\n\n"
               "def parse():\n"
               "    parser = argparse.ArgumentParser()\n"
               "    parser.add_argument(\n"
               "        \"--backend\",\n"
               "        choices=[\"qwen\", \"nllb\"],\n"
               "        default=\"qwen\",\n"
               "    )\n"
               "    return parser.parse_args()\n"
               "\n\n"
               "def dispatch(backend):\n"
               "    if backend == \"qwen\":\n"
               "        translate_locale_qwen()\n")

    def test_multiline_option_default_passes(self):
        """default="qwen" on its own line inside add_argument( is an option default, not a menu default."""
        root = project(self, {"scripts/translate_bundle.py": self._PARSER})
        self.assertEqual(evidence(root), [])

    def test_menu_default_beside_parser_still_reported(self):
        """A real menu default "qwen" in the same file still fires."""
        root = project(self, {"scripts/translate_bundle.py": self._PARSER
                              + "\n\ndef menu():\n    default = \"qwen\"\n    return ask(default=default)\n"})
        self.assertEqual(evidence(root), ["scripts/translate_bundle.py:20"])

    def test_untranslated_report_name_passes(self):
        """print_untranslated_detail reports untranslated strings; a default reaching it passes."""
        root = project(self, {"scripts/l10n_cli.py": "def menu(mode):\n    default = \"audit\"\n"
                              "    if mode == \"audit\":\n        print_untranslated_detail(report)\n"
                              "    elif mode == \"translate\":\n        run_translate(report)\n"})
        self.assertEqual(evidence(root), [])
        # The translate choice as the default still fires.
        root = project(self, {"scripts/l10n_cli.py": "def menu(mode):\n    default = \"translate\"\n"
                              "    if mode == \"audit\":\n        print_untranslated_detail(report)\n"
                              "    elif mode == \"translate\":\n        run_translate(report)\n"})
        self.assertEqual(evidence(root), ["scripts/l10n_cli.py:2"])


if __name__ == "__main__":
    unittest.main()
