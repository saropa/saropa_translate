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

    EXPECTED = {"try", "verify_locales", "check_locale_garbage", "readiness", "bad_translations", "semantic_check",
                "coverage_report", "qwen_status", "nllb_status", "models", "profile_storage", "run",
                "bench_run", "bench_speed", "bench_blind_export", "bench_report", "bench_rescore", "keys", "pc_profile",
                # The hub CLI subcommands (former scripts/saropa_translate.py).
                "status", "audit", "scan", "findings", "doctor", "settings",
                # The WS22 setup check.
                "setup",
                # The WS23 key scan subcommand.
                "keyscan",
                # WS09: the catalog gate and the manual write path.
                "catalog_check", "set",
                # Staged translation: the holding database's status, save and set-aside.
                "holding",
                # WS09 item 13: undo a run from its backup.
                "restore",
                # WS08: reports from an audit file.
                "report",
                # WS07 task 8: quality levels per string (C12).
                "levels",
                # Project registration (registry and first hub config).
                "projects",
                # WS24: rule-made English variants.
                "variants",
                # WS27 task 13: the read-only preview of what variants would write.
                "variety_preview",
                # Manual override import and the local ARB manifest rebuild.
                "import_overrides", "manifest",
                # WS11: the background daemon.
                "daemon",
                # WS25: the MCP server for LLM agents.
                "mcp",
                # Find and redo translations made by older engines.
                "redo",
                # plans/history/2026.12/2026.12.13/engine_upgrade.md: notice an old default model and upgrade it.
                "engines",
                # PLAN_qwen4_llamacpp_8gb.md: the hub's own llama.cpp server (status, install, download).
                "llamacpp",
                # The screen rebuild's commands (docs/contracts/).
                "health", "repair", "render", "lookup", "projconf", "guard",
                # Doubled Flutter plural forms (docs/contracts/plural-forms.v1.md).
                "plural_forms",
                # Remove Duplicate Texts: a language file that lists a text twice (docs/contracts/duplicate-keys.v1.md).
                "duplicate_keys",
                # Resolve Conflict: a language file left with git conflict markers (docs/contracts/resolve-conflict.v1.md).
                "resolve_conflict",
                # The tool's per-project issue database (docs/contracts/issues.v1.md).
                "issues",
                # The Problems list as one file for an AI (docs/contracts/problems-export.v1.md).
                "problems_export",
                # Brief for AI Tool: briefs, the backup before an edit and the check after it (docs/contracts/handover.v1.md).
                "handover",
                # Failed translations as a report for an AI (docs/contracts/failed-translations.v1.md).
                "failed_report",
                # UI plan 9.6: the project's own steps after a translation run.
                "after_run",
                # A website's page texts and pages (saropa.com migration).
                "site",
                # The project's own checks run together (docs/contracts/gates.v1.md).
                "gates",
                # One-time imports from an old project's data files (docs/contracts/legacy_import.v1.md).
                "legacy_import",
                # Brand and do-not-translate words: suggest, accept, reject (plan Phase 7, Decision 8).
                # Missing here, test_commands_present_once failed against the COMMANDS row in translate.py.
                "brands",
                # Keep the newest backups of each project; missing here, the exact-set check failed.
                "backups",
                # Hand-started check and format of the JSON language files (Setup > Languages > Format Files).
                "format_json",
                }

    def test_commands_present_once(self):
        """The commands of EXPECTED are subcommands, each named once.

        keys is the former scripts/keys.py and pc_profile the former
        scripts/pc_profile.py; status, audit, scan, findings, doctor and
        settings are the former scripts/saropa_translate.py; setup is WS22's;
        keyscan is WS23's; catalog_check and set are WS09's; report is WS08's;
        levels and projects are WS07's; variants is WS24's; variety_preview is WS27's; daemon is WS11's; engines is the
        engine upgrade's; health, repair, render, lookup, projconf and guard serve the screens;
        run is WS10's (the retired legacy port held the name, and translate is its alias).
        check and test are build steps, not translate.py
        commands.
        """
        names = [cmd.name for cmd in TRANSLATE_MODULE.COMMANDS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), self.EXPECTED)
        # package is a build step too (the VS Code install file); "full" does not run it.
        self.assertEqual(set(BUILD_MODULE.STEPS), {"check", "test", "package", "screens"})
        self.assertNotIn("package", BUILD_MODULE.MODES["full"])
        # screens opens a VS Code window, so it also runs only when asked for by name.
        self.assertNotIn("screens", BUILD_MODULE.MODES["full"])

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

    def test_echo_never_shows_argument_text(self):
        """The "Running:" line names the command and the argument count, never the arguments.

        Why: the menu printed the typed arguments verbatim, so a key typed
        into them reached the console in the clear, although keys' own
        parser refuses such an argument without repeating it. Redacting
        key-shaped tokens still let a short key through, so no argument text
        is printed at all.
        """
        # A fake provider-shaped key built at run time (no key literal in the repo),
        # plus a short one no key-shape check would catch.
        fake_key = "sk-ant-" + "Ab3" * 10
        short_key = "zq81"
        for row in ("keys", "bench_report"):
            with self.subTest(row=row):
                out = []
                number = str([c.name for c in TRANSLATE_MODULE.COMMANDS].index(row) + 1)
                with mock.patch("builtins.input", side_effect=[number, f"set deepl {fake_key} {short_key}"]), \
                        mock.patch.object(TRANSLATE_MODULE, "run_command", return_value=2) as fake_run, \
                        mock.patch("builtins.print",
                                   side_effect=lambda *a, **_k: out.append(" ".join(map(str, a)))):
                    self.assertEqual(TRANSLATE_MODULE.menu(), 2)
                printed = "\n".join(out)
                for secret in (fake_key, short_key):
                    self.assertNotIn(secret, printed)
                self.assertIn(f"Running: translate.py {row} with 4 arguments", printed)
                # The command itself still sees exactly what was typed.
                self.assertEqual(fake_run.call_args.args[1], ["set", "deepl", fake_key, short_key])

    def test_echo_without_arguments(self):
        """No arguments: the echo is the bare command line."""
        bench = TRANSLATE_MODULE.BY_NAME["bench_report"]
        self.assertEqual(TRANSLATE_MODULE.echo_line(bench, []), "Running: translate.py bench_report")
        self.assertIn("1 argument ", TRANSLATE_MODULE.echo_line(bench, ["--help"]))

    def test_unreadable_arguments_are_not_repeated(self):
        """An unclosed quote is reported without repeating the typed line (it may hold a key)."""
        number = str([c.name for c in TRANSLATE_MODULE.COMMANDS].index("keys") + 1)
        err = []
        with mock.patch("builtins.input", side_effect=[number, 'set "zq81secret']), \
                mock.patch.object(TRANSLATE_MODULE, "run_command") as fake_run, \
                mock.patch("sys.stdout"), \
                mock.patch("builtins.print", side_effect=lambda *a, **_k: err.append(" ".join(map(str, a)))):
            self.assertEqual(TRANSLATE_MODULE.menu(), 2)
        fake_run.assert_not_called()
        self.assertNotIn("zq81secret", "\n".join(err))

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


class TranslateGroupTests(unittest.TestCase):
    """Menu and --help headings: every command in exactly one group, numbers unchanged.

    Why: the commands are listed under group headings, and pick-by-number
    must keep meaning the row's position in COMMANDS.
    """

    def test_every_command_in_exactly_one_known_group(self):
        """Each row names one GROUPS key; no group is empty; group keys are unique."""
        keys = [key for key, _heading in TRANSLATE_MODULE.GROUPS]
        self.assertEqual(len(keys), len(set(keys)))
        for cmd in TRANSLATE_MODULE.COMMANDS:
            with self.subTest(cmd=cmd.name):
                self.assertIn(cmd.group, keys)
        used = {cmd.group for cmd in TRANSLATE_MODULE.COMMANDS}
        self.assertEqual(used, set(keys))
        # The listing shows each command once, under one heading.
        listed = [cmd.name for _heading, rows in TRANSLATE_MODULE.grouped() for _n, cmd in rows]
        self.assertEqual(sorted(listed), sorted(c.name for c in TRANSLATE_MODULE.COMMANDS))

    def test_groups_are_contiguous_so_numbers_run_in_order(self):
        """Rows of a group sit together in GROUPS order, so the menu numbers run 1..N down the screen."""
        order = [key for key, _heading in TRANSLATE_MODULE.GROUPS]
        ranks = [order.index(cmd.group) for cmd in TRANSLATE_MODULE.COMMANDS]
        self.assertEqual(ranks, sorted(ranks))
        numbers = [n for _heading, rows in TRANSLATE_MODULE.grouped() for n, _cmd in rows]
        self.assertEqual(numbers, list(range(1, len(TRANSLATE_MODULE.COMMANDS) + 1)))

    def test_help_and_menu_show_headings(self):
        """--help and the menu print every heading; picking by number and by name still work."""
        usage = TRANSLATE_MODULE.usage()
        for _key, heading in TRANSLATE_MODULE.GROUPS:
            self.assertIn(f"{heading}:", usage)
        for required in ("Checks:", "Benchmarks:", "Keys and setup:"):
            self.assertIn(required, usage)
        out = []
        with mock.patch("builtins.input", side_effect=["keys", "list"]), \
                mock.patch.object(TRANSLATE_MODULE, "run_command", return_value=0) as fake_run, \
                mock.patch("builtins.print", side_effect=lambda *a, **_k: out.append(" ".join(map(str, a)))):
            TRANSLATE_MODULE.menu()
        self.assertIn("\nKeys and setup:", "\n".join(out))
        self.assertEqual(fake_run.call_args.args[0].name, "keys")
        # The alias picks its row by name too.
        with mock.patch("builtins.input", side_effect=["translate", ""]), \
                mock.patch.object(TRANSLATE_MODULE, "run_command", return_value=0) as fake_run, \
                mock.patch("sys.stdout"):
            TRANSLATE_MODULE.menu()
        self.assertEqual(fake_run.call_args.args[0].name, "run")


class ReadmeTableTests(unittest.TestCase):
    """scripts/README.md lists the same commands, groups and order as COMMANDS.

    Why: the README table is written by hand and had fallen behind the
    command table (five rows were missing).
    """

    def test_readme_matches_the_command_table(self):
        """Each ### heading under translate.py is a group heading, holding that group's rows in order."""
        text = (REPO / "scripts" / "README.md").read_text(encoding="utf-8")
        section = text.split("## translate.py", 1)[1].split("\n## ", 1)[0]
        found: list[tuple[str, list[str]]] = []
        for line in section.splitlines():
            # A group heading starts a new list of rows.
            if line.startswith("### "):
                found.append((line[4:].strip(), []))
            # A command row: | `name` ... (the header and separator rows have no backtick).
            elif line.startswith("| `") and found:
                found[-1][1].append(line.split("`", 2)[1])
        expected = [(heading, [cmd.name for _n, cmd in rows]) for heading, rows in TRANSLATE_MODULE.grouped()]
        self.assertEqual(found, expected)


class BuildTests(unittest.TestCase):
    """build.py modes, failure handling and summary, with the steps replaced where they would recurse."""

    def _build(self, mode, codes, suites=(), answers=None):
        """Run build() with run_step faked; returns (exit, calls, output).

        ``codes`` maps a step to its exit code, or to a list of codes for
        successive attempts (Retry). Without ``answers`` the build has no
        console, so it never asks; with them each answer feeds the prompt.
        """
        calls = []
        queues = {name: list(value) if isinstance(value, list) else None for name, value in codes.items()}

        def fake_step(name, step_suites):
            """Record the step and return its scripted exit code (the next one when a list was given)."""
            calls.append((name, list(step_suites)))
            queue = queues[name]
            return (queue.pop(0) if queue is not None else codes[name]), 0.5

        feed = iter(answers or [])
        with mock.patch.object(BUILD_MODULE, "run_step", side_effect=fake_step), \
                mock.patch("sys.stdout") as out:
            def answer(prompt):
                """Show the prompt (as input() would) and give the next scripted answer."""
                print(prompt, end="")
                return next(feed)
            code = BUILD_MODULE.build(mode, list(suites), interactive=answers is not None, input_fn=answer)
        printed = "".join(str(c.args[0]) for c in out.write.call_args_list if c.args)
        return code, calls, printed

    def test_full_passes(self):
        """Full build runs check then test with the suites; exit 0 and a PASSED summary."""
        code, calls, printed = self._build("full", {"check": 0, "test": 0}, ["hub"])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [("check", ["hub"]), ("test", ["hub"])])
        self.assertIn("PASSED", printed)

    def test_failed_check_stops_build(self):
        """Without a console a failing check exits 1 unasked; the test step is NOT RUN."""
        code, calls, printed = self._build("full", {"check": 1, "test": 0})
        self.assertEqual(code, 1)
        self.assertEqual([c[0] for c in calls], ["check"])
        self.assertIn("NOT RUN", printed)
        self.assertIn("FAILED at check", printed)
        self.assertNotIn("[I]gnore", printed)

    def test_retry_runs_the_real_step_again(self):
        """Retry reruns the failed step; a pass on the second try is a clean PASSED build."""
        code, calls, printed = self._build("full", {"check": [1, 0], "test": 0}, answers=["r"])
        self.assertEqual(code, 0)
        self.assertEqual([c[0] for c in calls], ["check", "check", "test"])
        self.assertIn("[I]gnore", printed)
        self.assertIn("[build] PASSED", printed)

    def test_ignore_goes_on_lists_the_step_and_exits_non_zero(self):
        """Ignore runs the next step, lists the ignored step and keeps the failed step's exit code."""
        code, calls, printed = self._build("full", {"check": 1, "test": 0}, answers=["i"])
        self.assertEqual(code, 1)
        self.assertEqual([c[0] for c in calls], ["check", "test"])
        self.assertIn("ignored failures (1)", printed)
        self.assertIn("- check: exit 1", printed)
        self.assertIn("IGNORED FAILURE(S)", printed)
        self.assertNotIn("[build] PASSED", printed)

    def test_abort_stops_and_marks_the_rest_not_run(self):
        """Abort stops at once: the next step never runs and the exit code is the step's own."""
        code, calls, printed = self._build("full", {"check": 1, "test": 0}, answers=["a"])
        self.assertEqual(code, 1)
        self.assertEqual([c[0] for c in calls], ["check"])
        self.assertIn("NOT RUN", printed)
        self.assertIn("FAILED at check", printed)

    def test_a_typo_at_the_prompt_asks_again(self):
        """An unknown answer and a blank line ask again; there is no default answer."""
        code, calls, _printed = self._build("test", {"test": 2}, answers=["x", "", "a"])
        self.assertEqual(code, 3)
        self.assertEqual(len(calls), 1)

    def test_end_of_input_at_the_prompt_aborts(self):
        """End of input (a closed stdin) at the prompt means Abort, never a Retry loop."""
        def closed(_prompt):
            """A stdin that has ended."""
            raise EOFError
        with mock.patch.object(BUILD_MODULE, "run_step", return_value=(1, 0.1)) as step, mock.patch("sys.stdout"):
            self.assertEqual(BUILD_MODULE.build("check", [], interactive=True, input_fn=closed), 1)
        self.assertEqual(step.call_count, 1)

    def test_ignored_package_failure_moves_no_vsix(self):
        """Ignoring a failed package step writes nothing: build.py itself never moves a .vsix.

        The package step deletes a refused file and moves only a passed one
        (test_package_check covers that); here the root holds no new .vsix after the ignore.
        """
        before = set(REPO.glob("*.vsix"))
        code, calls, printed = self._build("package", {"package": 4}, answers=["i"])
        self.assertEqual(code, 4)
        self.assertEqual(set(REPO.glob("*.vsix")), before)
        self.assertIn("no .vsix reaches the project root", printed)

    def test_a_skipped_suite_is_not_plain_pass(self):
        """A step that reports a skip passes with the skip named; the verdict is not a plain PASSED."""
        def fake_step(name, _suites):
            """The test step passes with one skipped suite note."""
            return 0, 0.5, ["skipped suite extension: no node_modules"]
        with mock.patch.object(BUILD_MODULE, "run_step", side_effect=fake_step), \
                mock.patch("sys.stdout") as out:
            code = BUILD_MODULE.build("test", [], interactive=False)
        printed = "".join(str(c.args[0]) for c in out.write.call_args_list if c.args)
        self.assertEqual(code, 0)
        self.assertIn("PASS, 1 SKIPPED (skipped suite extension: no node_modules)", printed)
        self.assertIn("PASSED WITH SKIPS in test", printed)

    def test_run_step_collects_the_step_notes(self):
        """run_step hands the child a notes file and returns its lines, then deletes the file."""
        seen = {}

        def fake_run(cmd, cwd, env, check):
            """Write one note where the build said, as cmd_test does for a skipped suite."""
            seen["path"] = env[BUILD_MODULE.BUILD_NOTES_ENV]
            Path(seen["path"]).write_text("skipped suite extension: npm not on PATH\n", encoding="utf-8")
            return mock.Mock(returncode=0)
        with mock.patch.object(BUILD_MODULE.subprocess, "run", side_effect=fake_run):
            code, _seconds, notes = BUILD_MODULE.run_step("test", ["extension"])
        self.assertEqual((code, notes), (0, ["skipped suite extension: npm not on PATH"]))
        self.assertFalse(Path(seen["path"]).exists())

    def test_unreadable_notes_keep_the_exit_code(self):
        """Fix (review): an OSError reading the notes was reported as "could not start" and lost the exit code.

        Reading the notes file is made to fail with an OSError; the step's own
        exit code must still come back, with no notes.
        """
        with mock.patch.object(BUILD_MODULE.subprocess, "run", return_value=mock.Mock(returncode=3)), \
                mock.patch.object(Path, "read_text", side_effect=PermissionError("locked")):
            code, _seconds, notes = BUILD_MODULE.run_step("test", [])
        self.assertEqual((code, notes), (3, []))

    def test_no_prompt_flag_and_ci_never_ask(self):
        """--no-prompt (publish.py's own question covers the build) and CI=true turn the prompt off."""
        with mock.patch.object(BUILD_MODULE, "stdin_is_console", return_value=True), \
                mock.patch.dict(os.environ, {"CI": ""}):
            self.assertTrue(BUILD_MODULE.can_prompt())
            self.assertFalse(BUILD_MODULE.can_prompt(no_prompt=True))
            with mock.patch.dict(os.environ, {"CI": "true"}):
                self.assertFalse(BUILD_MODULE.can_prompt())
            with mock.patch.object(BUILD_MODULE, "build", return_value=3) as fake_build:
                self.assertEqual(BUILD_MODULE.main(["test", "--no-prompt", "hub"]), 3)
            fake_build.assert_called_once_with("test", ["hub"], interactive=False)

    def test_child_without_console_never_prompts(self):
        """A build child with a closed stdin fails its step without asking or hanging.

        The screens step rejects an unknown option in its argument parser,
        before any window opens, so this is a real failed step with no side effect.
        """
        result = _run(BUILD, "screens", "--no-such-option")
        self.assertEqual(result.returncode, 5, result.stdout[-2000:])
        self.assertNotIn("[I]gnore", result.stdout + result.stderr)
        self.assertIn("FAILED at screens", result.stdout)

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
        fake_build.assert_called_once_with("full", [], interactive=False)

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

    def test_unknown_suite_is_a_usage_error_before_any_step(self):
        """A mistyped suite exits 2 on the command line and runs no step; the menu asks again.

        Why: the name reached the test step, whose usage exit 2 the build
        reported as "tests failed" (exit 3), after a full check had run. In
        the menu a typo used to end the session; it now asks again.
        """
        with mock.patch.object(BUILD_MODULE, "run_step") as fake_step, \
                mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            self.assertEqual(BUILD_MODULE.main(["full", "hubb"]), 2)
            self.assertEqual(BUILD_MODULE.main(["test", "hub", "nope"]), 2)
            # Unknown suite, then end of input: asked twice, nothing run.
            with mock.patch("builtins.input", side_effect=["3", "hubb", EOFError()]) as asked:
                self.assertEqual(BUILD_MODULE.menu(), 0)
            self.assertEqual(asked.call_count, 3)
        fake_step.assert_not_called()

    def test_menu_typos_ask_again(self):
        """A wrong number, an unclosed quote and an unknown suite each ask again, then the build runs."""
        answers = ["9", "3", '"hub', "hubb", "hub"]
        with mock.patch("builtins.input", side_effect=answers), \
                mock.patch.object(BUILD_MODULE, "build", return_value=0) as fake_build, \
                mock.patch("sys.stdout"):
            self.assertEqual(BUILD_MODULE.menu(), 0)
        fake_build.assert_called_once_with("test", ["hub"])

    def test_menu_screens_options_typo_asks_again(self):
        """An unclosed quote in the screenshot options asks again instead of exiting."""
        with mock.patch("builtins.input", side_effect=["5", '"--tabs', "--tabs overview"]), \
                mock.patch.object(BUILD_MODULE, "build", return_value=0) as fake_build, \
                mock.patch("sys.stdout"):
            self.assertEqual(BUILD_MODULE.menu(), 0)
        fake_build.assert_called_once_with("screens", ["--tabs", "overview"])

    def test_suite_names_come_from_the_test_runner(self):
        """Help and the menu name every suite of suite_table.SUITES (daemon included).

        Why: the list was typed out in build.py and had drifted from the runner.
        The names now come from a data-only module, so build.py never runs the
        runner's module body; the runner reads the same table.
        """
        names = BUILD_MODULE._suite_names()
        self.assertIn("daemon", names)
        usage = BUILD_MODULE.usage()
        for name in names:
            self.assertIn(name, usage)
        self.assertEqual(BUILD_MODULE.unknown_suites(list(names)), [])
        import suite_table  # noqa: PLC0415
        self.assertEqual(names, tuple(suite_table.SUITES))
        # build.py reads the table, not the runner file.
        self.assertNotIn("cmd_test", BUILD_MODULE._suite_names.__code__.co_names)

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

    @unittest.skipUnless(os.name == "nt", "Windows splitting rules")
    def test_windows_quoted_option_value(self):
        """``--out="D:\\a b"`` is one argument with no quotes left in the path.

        Why: non-POSIX shlex split inside the quoted value, giving two
        arguments with the quote characters kept.
        """
        self.assertEqual(entry_console.split_args(r'--out="D:\tmp\my run\r.md" x'),
                         [r"--out=D:\tmp\my run\r.md", "x"])
        # An unclosed quote is still reported, not guessed.
        with self.assertRaises(ValueError):
            entry_console.split_args('--x "unclosed')

    def test_plain_flags(self):
        """Plain flags split on whitespace on every platform."""
        self.assertEqual(entry_console.split_args("--locales de,ja  --limit 5"),
                         ["--locales", "de,ja", "--limit", "5"])

    def test_edge_cases(self):
        """Empty line, blanks, tabs, '#', empty quotes, mixed quotes and unicode split predictably.

        Why: the splitter decides what every menu command receives; these
        are the inputs most likely to be typed by mistake.
        """
        cases = {
            "": [],
            "   \t ": [],
            "a\tb": ["a", "b"],
            # '#' is data, not a comment.
            "--title #1": ["--title", "#1"],
            # Empty quotes are an empty argument (an explicit empty value).
            '--name ""': ["--name", ""],
            # Quotes join words, and either kind may hold the other.
            "\"it's\" 'say \"hi\"'": ["it's", 'say "hi"'],
            # A quoted part inside a word joins the word.
            'pre"fix suf"fix': ["prefix suffix"],
            "--locale de --text Grüße": ["--locale", "de", "--text", "Grüße"],
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual(entry_console.split_args(line), expected)
        # Unclosed quotes of either kind are reported, never guessed.
        for line in ('a "b', "a 'b"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                entry_console.split_args(line)

    @unittest.skipUnless(os.name == "nt", "Windows splitting rules")
    def test_windows_backslash_edges(self):
        """A path ending in a backslash, UNC paths and a lone backslash keep every backslash.

        Why: with POSIX escapes ``"D:\\tmp\\"`` would swallow its closing
        quote; on Windows the escape character is off, so it does not.
        """
        cases = {
            r'--out "D:\tmp\"': ["--out", "D:\\tmp\\"],
            r"\\server\share\f.txt": [r"\\server\share\f.txt"],
            "\\": ["\\"],
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual(entry_console.split_args(line), expected)

    @unittest.skipIf(os.name == "nt", "POSIX splitting rules")
    def test_posix_backslash_escapes(self):
        """Elsewhere a backslash escapes as in a shell."""
        self.assertEqual(entry_console.split_args(r"a\ b c"), ["a b", "c"])

if __name__ == "__main__":
    unittest.main()
