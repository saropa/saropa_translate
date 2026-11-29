"""Tests for the two root entry points, ``scripts/translate.py`` and ``scripts/build.py``.

Why: the 15 former ``scripts/<name>.py`` entry points became subcommands of
``translate.py`` (translation tools) and steps of ``build.py`` (checks and
tests). These tests pin what that move promised: every command in the table
resolves to an existing file or module, arguments and exit codes pass
through unchanged, a missing console never blocks on a menu, neither entry
point sets the owner go-ahead, and a build stops at the first failure with
its documented exit code. Child processes here run only side-effect-free
paths (usage, ``--help``, refused or unknown input, the static check); the
build's test step is always replaced, so this suite never runs itself.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule); it also removes the owner go-ahead and
# target variables, which the child processes below inherit.
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import importlib.util  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

REPO = _SHARED.parents[1]
TRANSLATE = REPO / "scripts" / "translate.py"
BUILD = REPO / "scripts" / "build.py"
sys.path.insert(0, str(_SHARED))
import entry_console  # noqa: E402


def _load(path: Path, name: str):
    """Import an entry script as a module (scripts are not on sys.path)."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    # Registered before exec: @dataclass looks its module up in sys.modules
    # (with "from __future__ import annotations") and fails on a missing entry.
    sys.modules[spec.name] = module
    # Fix: exec_module writes scripts/__pycache__/<entry>.pyc when the tests
    # run without -B (a direct unittest run), leaving a cache folder at the
    # scripts/ root next to the two entry points. Bytecode writing is turned
    # off for this one import and restored after.
    saved = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = saved
    return module


# When the loads below started: a root .pyc written after this was written by them.
_LOAD_STARTED = time.time()
TRANSLATE_MODULE = _load(TRANSLATE, "translate_entry")
BUILD_MODULE = _load(BUILD, "build_entry")


def _run(entry: Path, *args: str) -> subprocess.CompletedProcess:
    """Run an entry point in a child with no console stdin; -B keeps __pycache__ out of the repo."""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    return subprocess.run([sys.executable, "-B", str(entry), *args], env=env, cwd=str(REPO),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300, check=False)


class TranslateTableTests(unittest.TestCase):
    """The COMMANDS table of translate.py is complete and every row points at something real."""

    EXPECTED = {"verify_locales", "check_locale_garbage", "bad_translations", "semantic_check",
                "coverage_report", "qwen_status", "nllb_status", "models", "profile_storage", "run",
                "bench_run", "bench_blind_export", "bench_report", "bench_rescore", "keys", "pc_profile",
                # The hub CLI subcommands (former scripts/saropa_translate.py).
                "status", "audit", "scan", "findings", "doctor", "settings",
                # The WS22 setup check.
                "setup",
                # The WS23 key scan subcommand.
                "keyscan",
                # WS09: the catalog gate and the manual write path.
                "catalog_check", "set",
                # WS08: reports from an audit file.
                "report",
                # WS07 task 8: quality levels per string (C12).
                "levels",
                # Project registration (registry and first hub config).
                "projects",
                # WS24: rule-made English variants.
                "variants",
                # WS11: the background daemon.
                "daemon",
                }

    def test_commands_present_once(self):
        """The 31 commands are subcommands, each named once.

        keys is the former scripts/keys.py and pc_profile the former
        scripts/pc_profile.py; status, audit, scan, findings, doctor and
        settings are the former scripts/saropa_translate.py; setup is WS22's;
        keyscan is WS23's; catalog_check and set are WS09's; report is WS08's;
        levels and projects are WS07's; variants is WS24's; daemon is WS11's; run is WS10's (the retired legacy port held the name, and translate is its alias). check and test are build steps, not translate.py
        commands.
        """
        names = [cmd.name for cmd in TRANSLATE_MODULE.COMMANDS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), self.EXPECTED)
        self.assertEqual(set(BUILD_MODULE.STEPS), {"check", "test"})

    def test_every_target_exists(self):
        """file rows name a command file, i18n rows an i18n module, the rest a library module."""
        for cmd in TRANSLATE_MODULE.COMMANDS:
            with self.subTest(cmd=cmd.name):
                # Each kind resolves its target in a different folder.
                if cmd.kind == "file":
                    self.assertTrue((TRANSLATE_MODULE.COMMANDS_DIR / cmd.target).is_file())
                    # The cmd_ prefix is what keeps the folder from shadowing modules.
                    self.assertTrue(cmd.target.startswith("cmd_"))
                elif cmd.kind == "i18n":
                    self.assertTrue((_SHARED / "i18n" / f"{cmd.target}.py").is_file())
                elif cmd.kind == "models":
                    self.assertTrue((TRANSLATE_MODULE.MODELS_DIR / f"{cmd.target}.py").is_file())
                # Hub rows name a module of the hub CLI package; the hub test
                # test_cli_dispatch checks that each one is a real subcommand.
                elif cmd.kind == "hub":
                    self.assertTrue((_SHARED / "hub" / "cli" / f"{cmd.target}.py").is_file())
                else:
                    self.assertEqual(cmd.kind, "storage")
                    self.assertTrue((_SHARED / "hub" / "storage.py").is_file())

    def test_every_command_file_is_reachable(self):
        """Every cmd_*.py file is used by exactly one of the two entry points."""
        files = {p.name for p in TRANSLATE_MODULE.COMMANDS_DIR.glob("cmd_*.py")}
        used = {cmd.target for cmd in TRANSLATE_MODULE.COMMANDS if cmd.kind == "file"}
        used |= {script for script, _code in BUILD_MODULE.STEPS.values()}
        self.assertEqual(files, used)


class TranslateDispatchTests(unittest.TestCase):
    """Child-process runs of translate.py on paths that change nothing."""

    def test_no_args_without_console_prints_usage(self):
        """No command and no console: usage on stderr, exit 2, no menu prompt."""
        result = _run(TRANSLATE)
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: translate.py", result.stderr)
        self.assertNotIn("Choose", result.stdout)

    def test_help_lists_every_command(self):
        """--help exits 0 and names every command."""
        result = _run(TRANSLATE, "--help")
        self.assertEqual(result.returncode, 0)
        for name in TranslateTableTests.EXPECTED:
            self.assertIn(name, result.stdout)

    def test_unknown_command_exits_two(self):
        """An unknown command (check now belongs to build.py) is a usage error."""
        result = _run(TRANSLATE, "check")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown command", result.stderr)

    def test_command_help_names_the_entry_point(self):
        """A file command's --help reaches its argparse, which names it as typed."""
        result = _run(TRANSLATE, "bench_report", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage: translate.py bench_report", result.stdout)

    def test_keys_keeps_its_exit_codes(self):
        """keys (the old scripts/keys.py) keeps exit 0 for --help and 2 for a refused or empty command line.

        Every case here is refused before the key store is opened, so the
        test reads and changes no stored key. The refusal must not echo the
        argument, which may be a key typed in the wrong place.
        """
        help_result = _run(TRANSLATE, "keys", "--help")
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("translate.py keys", help_result.stdout)
        # No subcommand: usage on stderr with the usage code, as before the move.
        self.assertEqual(_run(TRANSLATE, "keys").returncode, 2)
        # An unknown option is refused without being repeated.
        refused = _run(TRANSLATE, "keys", "set", "deepl", "--value=notakey123")
        self.assertEqual(refused.returncode, 2)
        self.assertNotIn("notakey123", refused.stdout + refused.stderr)

    def test_hub_command_help_names_the_entry_point(self):
        """A hub command's --help reaches the hub parser, which names translate.py (not saropa-translate)."""
        result = _run(TRANSLATE, "audit", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: translate.py", result.stdout)
        self.assertIn("audit", result.stdout)

    def test_pc_profile_keeps_its_flags(self):
        """pc_profile (the old scripts/pc_profile.py) --help exits 0 and lists its flags under translate.py.

        Only --help runs here: it exits in argparse before any probe, so
        nothing on the PC is read and no profile is written.
        """
        result = _run(TRANSLATE, "pc_profile", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: translate.py pc_profile", result.stdout)
        for flag in ("--write", "--show", "--gaps", "--json", "--out", "--expect"):
            self.assertIn(flag, result.stdout)
        # An unknown flag is an argparse usage error, exit 2, as before the move.
        self.assertEqual(_run(TRANSLATE, "pc_profile", "--no-such-flag").returncode, 2)

    def test_setup_help_reaches_the_hub_parser(self):
        """setup --help and setup check --help exit 0 through hub.cli; no check runs."""
        result = _run(TRANSLATE, "setup", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: translate.py setup", result.stdout)
        self.assertIn("check", result.stdout)
        sub = _run(TRANSLATE, "setup", "check", "--help")
        self.assertEqual(sub.returncode, 0, sub.stderr)
        self.assertIn("--profile", sub.stdout)

    def test_run_is_the_hub_run_and_translate_its_alias(self):
        """run and its alias translate both reach the hub's run parser; --help runs nothing."""
        self.assertIs(TRANSLATE_MODULE.BY_NAME["translate"], TRANSLATE_MODULE.BY_NAME["run"])
        self.assertNotIn("translate", [cmd.name for cmd in TRANSLATE_MODULE.COMMANDS])
        for name in ("run", "translate"):
            with self.subTest(name=name):
                result = _run(TRANSLATE, name, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--dry-run", result.stdout)
                self.assertNotIn("UNADAPTED", result.stderr + result.stdout)

    def test_aliases_never_shadow_a_command(self):
        """No alias is also a command name, and none repeats."""
        names = {cmd.name for cmd in TRANSLATE_MODULE.COMMANDS}
        aliases = [a for cmd in TRANSLATE_MODULE.COMMANDS for a in cmd.aliases]
        self.assertEqual(len(aliases), len(set(aliases)))
        self.assertFalse(names & set(aliases))

    def test_entry_points_set_no_environment(self):
        """Neither entry point writes an environment variable (so never the owner go-ahead)."""
        for entry in (TRANSLATE, BUILD):
            text = entry.read_text(encoding="utf-8")
            self.assertNotIn("environ[", text)
            self.assertNotIn("putenv", text)


class TranslateMenuTests(unittest.TestCase):
    """The translate.py menu, with input() and the command runner replaced (nothing runs)."""

    def _menu(self, answers):
        """Run menu() on scripted answers; returns (exit code, recorded run_command calls)."""
        calls = []

        def fake_run(cmd, args):
            """Record the dispatch instead of running the command."""
            calls.append((cmd.name, args))
            return 7

        with mock.patch("builtins.input", side_effect=list(answers)), \
                mock.patch.object(TRANSLATE_MODULE, "run_command", side_effect=fake_run), \
                mock.patch("sys.stdout"):
            code = TRANSLATE_MODULE.menu()
        return code, calls

    def test_number_and_args_dispatch(self):
        """A bad choice re-prompts; a number plus typed flags reach run_command; its code returns."""
        # The menu number is the table position, counted from 1.
        number = str([c.name for c in TRANSLATE_MODULE.COMMANDS].index("bench_run") + 1)
        code, calls = self._menu(["99", number, "--dry-run --locales de"])
        self.assertEqual(code, 7)
        self.assertEqual(calls, [("bench_run", ["--dry-run", "--locales", "de"])])

    def test_quit_runs_nothing(self):
        """q quits with exit 0 and runs nothing."""
        code, calls = self._menu(["q"])
        self.assertEqual((code, calls), (0, []))

    def test_blank_and_end_of_input_run_nothing(self):
        """A blank answer, or end of input at the prompt, exits 0 and runs nothing (owner ruling R3: no command opens this menu)."""
        self.assertEqual(self._menu([""]), (0, []))
        # mock raises an exception instance found in side_effect: Ctrl+Z / closed stdin.
        self.assertEqual(self._menu([EOFError()]), (0, []))

    def test_loading_the_entry_points_leaves_no_root_cache(self):
        """Loading translate.py and build.py as modules wrote no scripts/__pycache__ entry for them."""
        cache = REPO / "scripts" / "__pycache__"
        # Only files written since the loads count: an older leftover from a
        # run before this guard existed is not this run's doing.
        fresh = sorted(p.name for p in cache.glob("*.pyc")
                       if p.stat().st_mtime >= _LOAD_STARTED) if cache.is_dir() else []
        # Only the two entry points are imported from scripts/; a .pyc for
        # either would mean the dont_write_bytecode guard in _load failed.
        self.assertFalse([n for n in fresh if n.startswith(("translate.", "build."))], fresh)


class BuildTests(unittest.TestCase):
    """build.py modes, failure handling and summary, with the steps replaced where they would recurse."""

    def _build(self, mode, codes, suites=()):
        """Run build() with run_step faked to return ``codes`` per step; returns (exit, calls, output)."""
        calls = []

        def fake_step(name, step_suites):
            """Record the step and return its scripted exit code."""
            calls.append((name, list(step_suites)))
            return codes[name], 0.5

        with mock.patch.object(BUILD_MODULE, "run_step", side_effect=fake_step), \
                mock.patch("sys.stdout") as out:
            code = BUILD_MODULE.build(mode, list(suites))
        printed = "".join(str(c.args[0]) for c in out.write.call_args_list if c.args)
        return code, calls, printed

    def test_full_passes(self):
        """Full build runs check then test with the suites; exit 0 and a PASSED summary."""
        code, calls, printed = self._build("full", {"check": 0, "test": 0}, ["hub"])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [("check", ["hub"]), ("test", ["hub"])])
        self.assertIn("PASSED", printed)

    def test_failed_check_stops_build(self):
        """A failing check exits 1, the test step is skipped and never run."""
        code, calls, printed = self._build("full", {"check": 1, "test": 0})
        self.assertEqual(code, 1)
        self.assertEqual([c[0] for c in calls], ["check"])
        self.assertIn("SKIPPED", printed)
        self.assertIn("FAILED at check", printed)

    def test_failed_tests_exit_three(self):
        """Failing tests exit 3 whatever the runner's own code was."""
        code, _calls, printed = self._build("test", {"check": 0, "test": 2})
        self.assertEqual(code, 3)
        self.assertIn("(exit 2)", printed)

    def test_no_args_without_console_runs_full_build(self):
        """No arguments and no console: the full build runs unasked (no menu)."""
        with mock.patch.object(BUILD_MODULE, "stdin_is_console", return_value=False), \
                mock.patch.object(BUILD_MODULE, "build", return_value=0) as fake_build:
            self.assertEqual(BUILD_MODULE.main([]), 0)
        fake_build.assert_called_once_with("full", [])

    def test_menu_choice_and_suites(self):
        """Menu choice 3 (tests only) asks for suites and passes them on."""
        with mock.patch("builtins.input", side_effect=["3", "hub models"]), \
                mock.patch.object(BUILD_MODULE, "build", return_value=0) as fake_build, \
                mock.patch("sys.stdout"):
            self.assertEqual(BUILD_MODULE.menu(), 0)
        fake_build.assert_called_once_with("test", ["hub", "models"])

    def test_usage_errors(self):
        """Unknown mode and arguments after check are usage errors (exit 2); --help exits 0."""
        self.assertEqual(_run(BUILD, "publish").returncode, 2)
        self.assertEqual(_run(BUILD, "check", "extra").returncode, 2)
        result = _run(BUILD, "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage: build.py", result.stdout)

    def test_check_mode_runs_for_real(self):
        """build.py check runs the real static check in a child and reports PASSED."""
        result = _run(BUILD, "check")
        self.assertEqual(result.returncode, 0, result.stdout[-2000:])
        self.assertIn("[build] PASSED", result.stdout)


class SplitArgsTests(unittest.TestCase):
    """Menu argument splitting (shared by both entry points)."""

    @unittest.skipUnless(os.name == "nt", "Windows splitting rules")
    def test_windows_backslashes_and_quotes(self):
        """Backslashes in Windows paths survive; quotes around a token are removed."""
        args = entry_console.split_args(r'--in D:\tmp\run --out "D:\tmp\a b"')
        self.assertEqual(args, ["--in", r"D:\tmp\run", "--out", r"D:\tmp\a b"])

    def test_plain_flags(self):
        """Plain flags split on whitespace on every platform."""
        self.assertEqual(entry_console.split_args("--locales de,ja  --limit 5"),
                         ["--locales", "de,ja", "--limit", "5"])


if __name__ == "__main__":
    unittest.main()
